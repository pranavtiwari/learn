package iac

import "errors"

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

	errNotImplemented = errors.New("TODO: not implemented")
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

// Engine implements declarative IaC diffing, drift detection, state locking, and apply.
type Engine struct{}

// NewEngine creates an Engine backed by provider.
func NewEngine(provider Provider) *Engine {
	return &Engine{}
}

// DetectDrift checks persisted state against live provider state and returns sorted drifted IDs.
func (e *Engine) DetectDrift() ([]string, error) {
	return nil, errNotImplemented
}

// Plan computes ordered lifecycle steps transforming current state into desired.
func (e *Engine) Plan(desired []ResourceSpec) ([]PlanStep, error) {
	return nil, errNotImplemented
}

// Apply acquires the state lock, plans, and executes changes via provider.
func (e *Engine) Apply(desired []ResourceSpec) ([]PlanStep, error) {
	return nil, errNotImplemented
}

// CanaryState represents the rollout controller state.
type CanaryState string

const (
	CanaryActive     CanaryState = "ACTIVE"
	CanaryPromoted   CanaryState = "PROMOTED"
	CanaryRolledBack CanaryState = "ROLLED_BACK"
)

// SLOThreshold defines maximum allowable error rate and p99 latency during a canary stage.
type SLOThreshold struct {
	MaxErrorRate float64
	MaxP99Ms     float64
}

// CanaryMetrics holds observed telemetry for the current canary stage.
type CanaryMetrics struct {
	ErrorRate    float64
	P99LatencyMs float64
}

// CanaryController automates progressive traffic shifting with SLO-gated auto-rollback.
type CanaryController struct{}

// NewCanaryController initializes a CanaryController across stages (e.g., [5, 25, 100]).
func NewCanaryController(stages []int, slo SLOThreshold) *CanaryController {
	return &CanaryController{}
}

// Evaluate inspects current metrics and returns the new traffic percentage and rollout state.
func (c *CanaryController) Evaluate(m CanaryMetrics) (int, CanaryState) {
	return 0, CanaryActive
}
