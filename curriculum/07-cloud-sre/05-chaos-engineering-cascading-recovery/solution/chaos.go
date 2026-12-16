package chaos

import (
	"errors"
	"fmt"
	"math"
	"sort"
)

var errNotImplemented = errors.New("TODO: not implemented")

// FaultKind selects the injected fault.
type FaultKind int

const (
	FaultLatency FaultKind = iota
	FaultLoss
	FaultBlackout
	FaultGray
)

func (f FaultKind) String() string {
	switch f {
	case FaultLatency:
		return "latency"
	case FaultLoss:
		return "loss"
	case FaultBlackout:
		return "blackout"
	case FaultGray:
		return "gray"
	default:
		return "unknown"
	}
}

// Service is one node in the simulated topology.
type Service struct {
	Name         string
	Capacity     int // per instance, requests per tick
	Instances    int
	Dependencies []string
}

// Topology is a set of services with dependency edges.
type Topology struct {
	Services []Service
}

func (t Topology) serviceByName(name string) (Service, bool) {
	for _, s := range t.Services {
		if s.Name == name {
			return s, true
		}
	}
	return Service{}, false
}

func (t Topology) Validate() error {
	if len(t.Services) == 0 {
		return errors.New("topology must have at least one service")
	}
	seen := map[string]bool{}
	for _, s := range t.Services {
		if s.Name == "" {
			return errors.New("service name must not be empty")
		}
		if seen[s.Name] {
			return fmt.Errorf("duplicate service %q", s.Name)
		}
		seen[s.Name] = true
		if s.Capacity <= 0 {
			return fmt.Errorf("service %q capacity must be > 0", s.Name)
		}
		if s.Instances <= 0 {
			return fmt.Errorf("service %q instances must be > 0", s.Name)
		}
		for _, d := range s.Dependencies {
			if d == s.Name {
				return fmt.Errorf("service %q depends on itself", s.Name)
			}
		}
	}
	for _, s := range t.Services {
		for _, d := range s.Dependencies {
			if !seen[d] {
				return fmt.Errorf("service %q depends on unknown service %q", s.Name, d)
			}
		}
	}
	// Cycle detection (iterative DFS coloring).
	const (
		white = 0
		gray  = 1
		black = 2
	)
	color := map[string]int{}
	var visit func(name string) error
	visit = func(name string) error {
		color[name] = gray
		s, _ := t.serviceByName(name)
		for _, d := range s.Dependencies {
			switch color[d] {
			case gray:
				return fmt.Errorf("dependency cycle involving %q", d)
			case white:
				if err := visit(d); err != nil {
					return err
				}
			}
		}
		color[name] = black
		return nil
	}
	for _, s := range t.Services {
		if color[s.Name] == white {
			if err := visit(s.Name); err != nil {
				return err
			}
		}
	}
	return nil
}

// BlastRadius returns the target plus every service that transitively
// depends on it (sorted), and its fraction of all services.
func BlastRadius(t Topology, target string) ([]string, float64, error) {
	if err := t.Validate(); err != nil {
		return nil, 0, err
	}
	if _, ok := t.serviceByName(target); !ok {
		return nil, 0, fmt.Errorf("unknown target service %q", target)
	}
	// dependents[x] = services that directly depend on x.
	dependents := map[string][]string{}
	for _, s := range t.Services {
		for _, d := range s.Dependencies {
			dependents[d] = append(dependents[d], s.Name)
		}
	}
	affected := map[string]bool{target: true}
	stack := []string{target}
	for len(stack) > 0 {
		cur := stack[len(stack)-1]
		stack = stack[:len(stack)-1]
		for _, dep := range dependents[cur] {
			if !affected[dep] {
				affected[dep] = true
				stack = append(stack, dep)
			}
		}
	}
	out := make([]string, 0, len(affected))
	for name := range affected {
		out = append(out, name)
	}
	sort.Strings(out)
	return out, float64(len(out)) / float64(len(t.Services)), nil
}

// ExperimentConfig bounds a chaos experiment.
type ExperimentConfig struct {
	Target             string
	Fraction           float64 // fraction of target fleet faulted, (0,1]
	DurationTicks      int
	Fault              FaultKind
	LatencyMs          float64 // required for FaultLatency
	LossRate           float64 // required for FaultLoss, in (0,1)
	MaxAffectedPercent float64 // max blast-radius fraction allowed, (0,1]
}

// ExperimentPlan is a validated experiment.
type ExperimentPlan struct {
	Target             string
	Affected           []string
	AffectedFraction   float64
	Fraction           float64
	DurationTicks      int
	Fault              FaultKind
	LatencyMs          float64
	LossRate           float64
	MaxAffectedPercent float64
}

func validFault(f FaultKind) bool {
	return f == FaultLatency || f == FaultLoss || f == FaultBlackout || f == FaultGray
}

func PlanExperiment(t Topology, cfg ExperimentConfig) (ExperimentPlan, error) {
	if err := t.Validate(); err != nil {
		return ExperimentPlan{}, err
	}
	if _, ok := t.serviceByName(cfg.Target); !ok {
		return ExperimentPlan{}, fmt.Errorf("unknown target service %q", cfg.Target)
	}
	if !(cfg.Fraction > 0 && cfg.Fraction <= 1) {
		return ExperimentPlan{}, errors.New("fraction must be in (0,1]")
	}
	if cfg.DurationTicks <= 0 {
		return ExperimentPlan{}, errors.New("duration ticks must be > 0")
	}
	if !(cfg.MaxAffectedPercent > 0 && cfg.MaxAffectedPercent <= 1) {
		return ExperimentPlan{}, errors.New("max affected percent must be in (0,1]")
	}
	if !validFault(cfg.Fault) {
		return ExperimentPlan{}, fmt.Errorf("unknown fault kind %d", int(cfg.Fault))
	}
	if cfg.Fault == FaultLatency && !(cfg.LatencyMs > 0) {
		return ExperimentPlan{}, errors.New("latency fault requires LatencyMs > 0")
	}
	if cfg.Fault == FaultLoss && !(cfg.LossRate > 0 && cfg.LossRate < 1) {
		return ExperimentPlan{}, errors.New("loss fault requires LossRate in (0,1)")
	}
	affected, frac, err := BlastRadius(t, cfg.Target)
	if err != nil {
		return ExperimentPlan{}, err
	}
	if frac > cfg.MaxAffectedPercent {
		return ExperimentPlan{}, fmt.Errorf("blast radius %.3f exceeds max allowed %.3f", frac, cfg.MaxAffectedPercent)
	}
	return ExperimentPlan{
		Target:             cfg.Target,
		Affected:           affected,
		AffectedFraction:   frac,
		Fraction:           cfg.Fraction,
		DurationTicks:      cfg.DurationTicks,
		Fault:              cfg.Fault,
		LatencyMs:          cfg.LatencyMs,
		LossRate:           cfg.LossRate,
		MaxAffectedPercent: cfg.MaxAffectedPercent,
	}, nil
}

// SteadyState is the hypothesis verified during a run.
type SteadyState struct {
	MinSuccessRate float64
	MaxP95Ms       float64
}

func VerifySteadyState(stats []TickStats, ss SteadyState) bool {
	if len(stats) == 0 {
		return false
	}
	if !(ss.MinSuccessRate >= 0 && ss.MinSuccessRate <= 1) || !(ss.MaxP95Ms > 0) {
		return false
	}
	for _, s := range stats {
		if s.SuccessRate < ss.MinSuccessRate || s.P95Ms > ss.MaxP95Ms {
			return false
		}
	}
	return true
}

// FirstRecoveryTick returns the first tick at/above minSuccessRate after a
// tick below it, stats[0].Tick if no tick ever dips, or -1 if none recovers.
func FirstRecoveryTick(stats []TickStats, minSuccessRate float64) int {
	if len(stats) == 0 {
		return -1
	}
	seenBelow := false
	for _, s := range stats {
		if s.SuccessRate < minSuccessRate {
			seenBelow = true
		} else if seenBelow {
			return s.Tick
		}
	}
	if !seenBelow {
		return stats[0].Tick
	}
	return -1
}

// DefenseConfig tunes retry / bulkhead / shedding defenses.
type DefenseConfig struct {
	MaxRetries         int     // 0 = no retries
	RetryBudgetPercent float64 // 0 = unlimited; else cap retries/tick at % of BaseLoad
	BulkheadLimit      int     // 0 = unlimited; else max attempted/tick
	LoadShedThreshold  float64 // 0 = disabled; else shed above threshold*effectiveCapacity
}

// SimConfig configures a deterministic simulation run.
type SimConfig struct {
	BaseLoad   int // fresh requests per tick
	Ticks      int
	FaultStart int
	Defense    DefenseConfig
}

// TickStats is one tick of aggregate service behavior.
type TickStats struct {
	Tick        int
	Offered     int // BaseLoad + retry backlog presented this tick
	Attempted   int // after bulkhead / shedding
	Succeeded   int
	Failed      int     // attempted but not succeeded (incl. gray failures)
	Shed        int     // dropped before attempting (fail fast, not retried)
	Retried     int     // retry backlog presented this tick
	SuccessRate float64 // Succeeded / Offered
	P95Ms       float64
}

func validateDefense(d DefenseConfig) error {
	if d.MaxRetries < 0 {
		return errors.New("max retries must be >= 0")
	}
	if !(d.RetryBudgetPercent >= 0 && d.RetryBudgetPercent <= 100) {
		return errors.New("retry budget percent must be in [0,100]")
	}
	if d.BulkheadLimit < 0 {
		return errors.New("bulkhead limit must be >= 0")
	}
	if !(d.LoadShedThreshold >= 0 && d.LoadShedThreshold <= 10) {
		return errors.New("load shed threshold must be in [0,10]")
	}
	return nil
}

// Simulate runs the deterministic tick simulation (no real fault injection).
//
// The target's effective capacity during the fault window blends the
// healthy fleet fraction with the faulted fraction's degraded factor:
// blackout 0, loss (1-LossRate), latency 100/(100+LatencyMs), gray 0.5
// (plus 30% of nominal successes silently failing). Attempting more than
// effective capacity thrashes: successes = cap^2/attempted. Failed attempts
// re-enter as a retry backlog of MaxRetries/(MaxRetries+1) of failures
// (capped by the retry budget); shed requests fail fast and never retry.
// This is what makes an undefended system metastable: after the fault ends,
// the backlog alone keeps attempted >> capacity and throughput collapsed.
func Simulate(t Topology, plan ExperimentPlan, cfg SimConfig) ([]TickStats, error) {
	if err := t.Validate(); err != nil {
		return nil, err
	}
	svc, ok := t.serviceByName(plan.Target)
	if !ok {
		return nil, fmt.Errorf("unknown target service %q", plan.Target)
	}
	if !(plan.Fraction > 0 && plan.Fraction <= 1) {
		return nil, errors.New("plan fraction must be in (0,1]")
	}
	if plan.DurationTicks <= 0 {
		return nil, errors.New("plan duration ticks must be > 0")
	}
	if !validFault(plan.Fault) {
		return nil, fmt.Errorf("unknown fault kind %d", int(plan.Fault))
	}
	if cfg.BaseLoad <= 0 {
		return nil, errors.New("base load must be > 0")
	}
	if cfg.Ticks <= 0 {
		return nil, errors.New("ticks must be > 0")
	}
	if cfg.FaultStart < 0 || cfg.FaultStart >= cfg.Ticks {
		return nil, errors.New("fault start must be in [0,ticks)")
	}
	if err := validateDefense(cfg.Defense); err != nil {
		return nil, err
	}

	capacity := float64(svc.Capacity * svc.Instances)
	retryFraction := 0.0
	if cfg.Defense.MaxRetries > 0 {
		retryFraction = float64(cfg.Defense.MaxRetries) / float64(cfg.Defense.MaxRetries+1)
	}
	budgetCap := math.MaxInt
	if cfg.Defense.RetryBudgetPercent > 0 {
		budgetCap = int(cfg.Defense.RetryBudgetPercent / 100 * float64(cfg.BaseLoad))
	}

	stats := make([]TickStats, 0, cfg.Ticks)
	backlog := 0
	for tick := 0; tick < cfg.Ticks; tick++ {
		inFault := tick >= cfg.FaultStart && tick < cfg.FaultStart+plan.DurationTicks
		effCap := capacity
		if inFault {
			var factor float64
			switch plan.Fault {
			case FaultBlackout:
				factor = 0
			case FaultLoss:
				factor = 1 - plan.LossRate
			case FaultLatency:
				factor = 100 / (100 + plan.LatencyMs)
			case FaultGray:
				factor = 0.5
			}
			effCap = capacity * ((1 - plan.Fraction) + plan.Fraction*factor)
		}

		offered := cfg.BaseLoad + backlog
		shedLimit := math.MaxInt
		if cfg.Defense.BulkheadLimit > 0 {
			shedLimit = cfg.Defense.BulkheadLimit
		}
		if cfg.Defense.LoadShedThreshold > 0 {
			lim := int(effCap * cfg.Defense.LoadShedThreshold)
			if lim < shedLimit {
				shedLimit = lim
			}
		}
		attempted := offered
		if attempted > shedLimit {
			attempted = shedLimit
		}
		shed := offered - attempted

		var successF float64
		if float64(attempted) <= effCap {
			successF = float64(attempted)
		} else if attempted > 0 {
			successF = effCap * effCap / float64(attempted)
		}
		if inFault && plan.Fault == FaultGray {
			successF *= 0.7 // silent wrong/partial responses count as failures
		}
		succeeded := int(successF)
		if succeeded > attempted {
			succeeded = attempted
		}
		failed := attempted - succeeded

		nextBacklogF := float64(failed) * retryFraction
		if nextBacklogF > float64(budgetCap) {
			nextBacklogF = float64(budgetCap)
		}
		retriedNow := backlog
		backlog = int(nextBacklogF)

		util := 1.0
		if effCap > 0 {
			util = math.Max(1, float64(attempted)/effCap)
		} else if attempted > 0 {
			util = float64(attempted)
		}
		p95 := 20 * util
		if inFault {
			if plan.Fault == FaultLatency {
				p95 += plan.LatencyMs * plan.Fraction
			}
			if plan.Fault == FaultGray {
				p95 *= 1.5
			}
		}
		stats = append(stats, TickStats{
			Tick:        tick,
			Offered:     offered,
			Attempted:   attempted,
			Succeeded:   succeeded,
			Failed:      failed,
			Shed:        shed,
			Retried:     retriedNow,
			SuccessRate: float64(succeeded) / float64(offered),
			P95Ms:       p95,
		})
	}
	return stats, nil
}

// AdaptiveLimiter is an AIMD concurrency limiter: additive increase on
// success (by 1/limit per success), multiplicative decrease on failure.
type AdaptiveLimiter struct {
	limit float64
	min   float64
	max   float64
}

func NewAdaptiveLimiter(initial, minLimit, maxLimit float64) (*AdaptiveLimiter, error) {
	if !(minLimit > 0) || !(maxLimit >= minLimit) || !(initial >= minLimit && initial <= maxLimit) {
		return nil, errors.New("require 0 < min <= initial <= max")
	}
	if math.IsNaN(initial) || math.IsNaN(minLimit) || math.IsNaN(maxLimit) {
		return nil, errors.New("limits must not be NaN")
	}
	return &AdaptiveLimiter{limit: initial, min: minLimit, max: maxLimit}, nil
}

func (l *AdaptiveLimiter) Allow() bool { return l != nil && l.limit >= 1 }

func (l *AdaptiveLimiter) OnSuccess(rttMs float64) {
	if l == nil || !(rttMs > 0) || math.IsNaN(rttMs) || math.IsInf(rttMs, 0) {
		return
	}
	l.limit += 1 / l.limit
	if l.limit > l.max {
		l.limit = l.max
	}
}

func (l *AdaptiveLimiter) OnFailure() {
	if l == nil {
		return
	}
	l.limit /= 2
	if l.limit < l.min {
		l.limit = l.min
	}
}

func (l *AdaptiveLimiter) Limit() float64 {
	if l == nil {
		return 0
	}
	return l.limit
}
