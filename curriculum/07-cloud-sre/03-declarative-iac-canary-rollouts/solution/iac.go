package iac

import (
	"errors"
	"fmt"
	"maps"
	"slices"
	"sync"
	"sync/atomic"
)

// Action specifies the planned lifecycle operation on a resource.
type Action string

const (
	ActionCreate  Action = "CREATE"
	ActionUpdate  Action = "UPDATE"
	ActionReplace Action = "REPLACE"
	ActionDestroy Action = "DESTROY"
	ActionNoop    Action = "NOOP"
)

var (
	// ErrStateLocked is returned when Apply is invoked while another Apply holds the state lock.
	ErrStateLocked = errors.New("state is locked")
	// ErrCycleDetected is returned when DependsOn references form a dependency cycle.
	ErrCycleDetected = errors.New("dependency cycle detected")
)

// ResourceSpec describes the desired state of one infrastructure resource.
type ResourceSpec struct {
	ID            string
	Type          string
	Attrs         map[string]string
	DependsOn     []string
	ImmutableKeys []string
}

// PlanStep describes a single planned or applied resource transition.
type PlanStep struct {
	ID     string
	Action Action
}

// Provider abstracts cloud CRUD operations for Engine.
type Provider interface {
	Create(spec ResourceSpec) error
	Update(spec ResourceSpec) error
	Delete(id string) error
	Read(id string) (map[string]string, bool, error)
}

type trackedResource struct {
	spec  ResourceSpec
	attrs map[string]string
}

func cloneSpec(s ResourceSpec) ResourceSpec {
	return ResourceSpec{
		ID:            s.ID,
		Type:          s.Type,
		Attrs:         maps.Clone(s.Attrs),
		DependsOn:     slices.Clone(s.DependsOn),
		ImmutableKeys: slices.Clone(s.ImmutableKeys),
	}
}

// Engine implements declarative IaC diffing, drift detection, state locking, and apply.
type Engine struct {
	provider Provider
	locked   atomic.Bool
	mu       sync.Mutex
	state    map[string]trackedResource
}

// NewEngine creates an Engine backed by provider.
func NewEngine(provider Provider) *Engine {
	return &Engine{
		provider: provider,
		state:    make(map[string]trackedResource),
	}
}

// DetectDrift checks persisted state against live provider state and returns sorted drifted IDs.
func (e *Engine) DetectDrift() ([]string, error) {
	e.mu.Lock()
	snapshot := make(map[string]trackedResource, len(e.state))
	for k, v := range e.state {
		snapshot[k] = v
	}
	e.mu.Unlock()

	var drifted []string
	for id, tr := range snapshot {
		live, exists, err := e.provider.Read(id)
		if err != nil {
			return nil, err
		}
		if !exists || !maps.Equal(live, tr.attrs) {
			drifted = append(drifted, id)
		}
	}
	slices.Sort(drifted)
	return drifted, nil
}

func topoSortSpecs(specs []ResourceSpec, strict bool) ([]ResourceSpec, error) {
	byID := make(map[string]ResourceSpec, len(specs))
	for _, s := range specs {
		if strict {
			if _, dup := byID[s.ID]; dup {
				return nil, fmt.Errorf("iac: duplicate resource ID %q", s.ID)
			}
		}
		byID[s.ID] = s
	}

	inDeg := make(map[string]int, len(specs))
	children := make(map[string][]string, len(specs))
	for _, s := range specs {
		inDeg[s.ID] = 0
	}
	for _, s := range specs {
		seenDep := make(map[string]bool, len(s.DependsOn))
		for _, dep := range s.DependsOn {
			if seenDep[dep] {
				continue
			}
			seenDep[dep] = true
			if _, ok := byID[dep]; !ok {
				if strict {
					return nil, fmt.Errorf("iac: resource %q depends on unknown resource %q", s.ID, dep)
				}
				continue
			}
			inDeg[s.ID]++
			children[dep] = append(children[dep], s.ID)
		}
	}

	var ready []string
	for _, s := range specs {
		if inDeg[s.ID] == 0 {
			ready = append(ready, s.ID)
		}
	}
	slices.Sort(ready)

	var order []ResourceSpec
	for len(ready) > 0 {
		cur := ready[0]
		ready = ready[1:]
		order = append(order, byID[cur])

		deps := slices.Clone(children[cur])
		slices.Sort(deps)
		for _, nxt := range deps {
			inDeg[nxt]--
			if inDeg[nxt] == 0 {
				ready = append(ready, nxt)
				slices.Sort(ready)
			}
		}
	}
	if len(order) != len(specs) {
		return nil, ErrCycleDetected
	}
	return order, nil
}

// Plan computes ordered lifecycle steps transforming current state into desired.
func (e *Engine) Plan(desired []ResourceSpec) ([]PlanStep, error) {
	ordered, err := topoSortSpecs(desired, true)
	if err != nil {
		return nil, err
	}

	e.mu.Lock()
	snapshot := make(map[string]trackedResource, len(e.state))
	for k, v := range e.state {
		snapshot[k] = v
	}
	e.mu.Unlock()

	desiredSet := make(map[string]bool, len(ordered))
	for _, spec := range ordered {
		desiredSet[spec.ID] = true
	}

	var steps []PlanStep

	// Destroy resources no longer in desired in reverse dependency order BEFORE
	// any ActionReplace deletes dependencies that removed dependents rely on.
	var toDestroy []ResourceSpec
	for id, tr := range snapshot {
		if !desiredSet[id] {
			toDestroy = append(toDestroy, tr.spec)
		}
	}
	if len(toDestroy) > 0 {
		destroyTopo, err := topoSortSpecs(toDestroy, false)
		if err != nil {
			slices.SortFunc(toDestroy, func(a, b ResourceSpec) int {
				if a.ID < b.ID {
					return -1
				}
				if a.ID > b.ID {
					return 1
				}
				return 0
			})
			for _, spec := range toDestroy {
				steps = append(steps, PlanStep{ID: spec.ID, Action: ActionDestroy})
			}
		} else {
			for i := len(destroyTopo) - 1; i >= 0; i-- {
				steps = append(steps, PlanStep{ID: destroyTopo[i].ID, Action: ActionDestroy})
			}
		}
	}

	for _, spec := range ordered {
		_, tracked := snapshot[spec.ID]
		if !tracked {
			steps = append(steps, PlanStep{ID: spec.ID, Action: ActionCreate})
			continue
		}
		live, exists, err := e.provider.Read(spec.ID)
		if err != nil {
			return nil, err
		}
		if !exists {
			steps = append(steps, PlanStep{ID: spec.ID, Action: ActionCreate})
			continue
		}
		if maps.Equal(live, spec.Attrs) {
			steps = append(steps, PlanStep{ID: spec.ID, Action: ActionNoop})
			continue
		}
		immutableChanged := false
		for _, k := range spec.ImmutableKeys {
			oldVal, oldOk := live[k]
			newVal, newOk := spec.Attrs[k]
			if oldOk != newOk || oldVal != newVal {
				immutableChanged = true
				break
			}
		}
		if immutableChanged {
			steps = append(steps, PlanStep{ID: spec.ID, Action: ActionReplace})
		} else {
			steps = append(steps, PlanStep{ID: spec.ID, Action: ActionUpdate})
		}
	}

	return steps, nil
}

// Apply acquires the state lock, plans, and executes changes via provider.
func (e *Engine) Apply(desired []ResourceSpec) ([]PlanStep, error) {
	if !e.locked.CompareAndSwap(false, true) {
		return nil, ErrStateLocked
	}
	defer e.locked.Store(false)

	steps, err := e.Plan(desired)
	if err != nil {
		return nil, err
	}

	specByID := make(map[string]ResourceSpec, len(desired))
	for _, s := range desired {
		specByID[s.ID] = cloneSpec(s)
	}

	var applied []PlanStep
	for _, step := range steps {
		switch step.Action {
		case ActionNoop:
			spec := cloneSpec(specByID[step.ID])
			e.mu.Lock()
			e.state[spec.ID] = trackedResource{spec: spec, attrs: maps.Clone(spec.Attrs)}
			e.mu.Unlock()
			applied = append(applied, step)
		case ActionCreate:
			spec := cloneSpec(specByID[step.ID])
			if err := e.provider.Create(cloneSpec(spec)); err != nil {
				return applied, err
			}
			e.mu.Lock()
			e.state[spec.ID] = trackedResource{spec: spec, attrs: maps.Clone(spec.Attrs)}
			e.mu.Unlock()
			applied = append(applied, step)
		case ActionUpdate:
			spec := cloneSpec(specByID[step.ID])
			if err := e.provider.Update(cloneSpec(spec)); err != nil {
				return applied, err
			}
			e.mu.Lock()
			e.state[spec.ID] = trackedResource{spec: spec, attrs: maps.Clone(spec.Attrs)}
			e.mu.Unlock()
			applied = append(applied, step)
		case ActionReplace:
			spec := cloneSpec(specByID[step.ID])
			if err := e.provider.Delete(spec.ID); err != nil {
				return applied, err
			}
			e.mu.Lock()
			delete(e.state, spec.ID)
			e.mu.Unlock()
			if err := e.provider.Create(cloneSpec(spec)); err != nil {
				return applied, err
			}
			e.mu.Lock()
			e.state[spec.ID] = trackedResource{spec: spec, attrs: maps.Clone(spec.Attrs)}
			e.mu.Unlock()
			applied = append(applied, step)
		case ActionDestroy:
			if err := e.provider.Delete(step.ID); err != nil {
				return applied, err
			}
			e.mu.Lock()
			delete(e.state, step.ID)
			e.mu.Unlock()
			applied = append(applied, step)
		}
	}
	return applied, nil
}

// ---------------------------------------------------------------------------
// Progressive Canary Controller
// ---------------------------------------------------------------------------
type CanaryState string

const (
	CanaryActive     CanaryState = "ACTIVE"
	CanaryPromoted   CanaryState = "PROMOTED"
	CanaryRolledBack CanaryState = "ROLLED_BACK"
)

type SLOThreshold struct {
	MaxErrorRate float64
	MaxP99Ms     float64
}

type CanaryMetrics struct {
	ErrorRate    float64
	P99LatencyMs float64
}

type CanaryController struct {
	stages []int
	slo    SLOThreshold
	idx    int
	state  CanaryState
}

// NewCanaryController initializes a CanaryController across stages (e.g., [5, 25, 100]).
func NewCanaryController(stages []int, slo SLOThreshold) *CanaryController {
	if len(stages) == 0 {
		stages = []int{100}
	}
	return &CanaryController{
		stages: slices.Clone(stages),
		slo:    slo,
		idx:    0,
		state:  CanaryActive,
	}
}

// Evaluate inspects current metrics and returns the new traffic percentage and rollout state.
func (c *CanaryController) Evaluate(m CanaryMetrics) (int, CanaryState) {
	if c.state == CanaryRolledBack {
		return 0, CanaryRolledBack
	}
	if c.state == CanaryPromoted {
		return c.stages[len(c.stages)-1], CanaryPromoted
	}
	if m.ErrorRate > c.slo.MaxErrorRate || m.P99LatencyMs > c.slo.MaxP99Ms {
		c.state = CanaryRolledBack
		return 0, CanaryRolledBack
	}
	if c.idx+1 < len(c.stages) {
		c.idx++
	}
	if c.idx == len(c.stages)-1 {
		c.state = CanaryPromoted
	}
	return c.stages[c.idx], c.state
}
