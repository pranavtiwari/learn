package chaos

import (
	"errors"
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

func (t Topology) Validate() error { return errNotImplemented }

// BlastRadius returns the target plus every service that transitively
// depends on it (sorted), and its fraction of all services.
func BlastRadius(t Topology, target string) ([]string, float64, error) {
	return nil, 0, errNotImplemented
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

func PlanExperiment(t Topology, cfg ExperimentConfig) (ExperimentPlan, error) {
	return ExperimentPlan{}, errNotImplemented
}

// SteadyState is the hypothesis verified during a run.
type SteadyState struct {
	MinSuccessRate float64
	MaxP95Ms       float64
}

func VerifySteadyState(stats []TickStats, ss SteadyState) bool { return false }

// FirstRecoveryTick returns the first tick at/above minSuccessRate after a
// tick below it, stats[0].Tick if no tick ever dips, or -1 if none recovers.
func FirstRecoveryTick(stats []TickStats, minSuccessRate float64) int { return -1 }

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

// Simulate runs the deterministic tick simulation (no real fault injection).
func Simulate(t Topology, plan ExperimentPlan, cfg SimConfig) ([]TickStats, error) {
	return nil, errNotImplemented
}

// AdaptiveLimiter is an AIMD concurrency limiter.
type AdaptiveLimiter struct{}

func NewAdaptiveLimiter(initial, minLimit, maxLimit float64) (*AdaptiveLimiter, error) {
	return nil, errNotImplemented
}

func (l *AdaptiveLimiter) Allow() bool             { return false }
func (l *AdaptiveLimiter) OnSuccess(rttMs float64) {}
func (l *AdaptiveLimiter) OnFailure()              {}
func (l *AdaptiveLimiter) Limit() float64          { return 0 }

// Ensure sort is available for starter helpers (kept identical in solution).
var _ = sort.Strings
