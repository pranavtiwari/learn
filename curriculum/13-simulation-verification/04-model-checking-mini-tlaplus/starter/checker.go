package modelchecker

type State interface {
	Key() string
}

type Transition struct {
	Action string
	Next   State
}

type Invariant struct {
	Name  string
	Check func(State) bool
}

type Spec struct {
	Init          []State
	Next          func(State) []Transition
	Invariants    []Invariant
	AllowDeadlock bool
	Terminal      func(State) bool
}

type TraceStep struct {
	Action string
	State  State
}

type ViolationKind string

const (
	ViolationNone       ViolationKind = ""
	ViolationInvariant  ViolationKind = "invariant"
	ViolationDeadlock   ViolationKind = "deadlock"
	ViolationStateLimit ViolationKind = "state_limit"
)

type CheckResult struct {
	OK             bool
	StatesExplored int
	MaxDepth       int
	Violation      ViolationKind
	InvariantName  string
	Trace          []TraceStep
}

// Check performs exhaustive BFS state-space exploration on spec up to maxStates unique states
// (unlimited if maxStates <= 0) and returns the shortest counterexample trace on any failure.
func Check(spec Spec, maxStates int) CheckResult {
	// TODO: Implement explicit-state BFS with canonical Key() deduplication,
	// invariant checking, deadlock detection (respecting Terminal & AllowDeadlock),
	// maxStates bounding, and parent-pointer trace reconstruction.
	return CheckResult{
		OK:        false,
		Violation: "TODO: not implemented",
	}
}

// LockSpec models two nodes competing for a shared lock.
// When atomicAcquire is false, nodes check (lock == -1) and write (lock = id) in two separate steps.
// When atomicAcquire is true, checking and acquiring happen atomically in one transition.
func LockSpec(atomicAcquire bool) Spec {
	// TODO: Return a Spec modeling the 2-node lock protocol with a MutualExclusion invariant.
	return Spec{}
}

// TwoPhaseCommitSpec models a coordinator and two resource managers.
// When allowPrematureAbort is true, a Prepared RM can unilaterally abort, violating Consistency.
// When allowPrematureAbort is false, Prepared RMs must honor the coordinator's decision.
func TwoPhaseCommitSpec(allowPrematureAbort bool) Spec {
	// TODO: Return a Spec modeling 2PC with a Consistency invariant and Terminal predicate.
	return Spec{}
}
