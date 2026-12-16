package modelchecker

import (
	"fmt"
	"testing"
)

type intState int

func (s intState) Key() string { return fmt.Sprintf("%d", int(s)) }

type graphState string

func (s graphState) Key() string { return string(s) }

func TestInitInvariantViolation(t *testing.T) {
	spec := Spec{
		Init: []State{intState(-1)},
		Invariants: []Invariant{
			{
				Name:  "NonNegative",
				Check: func(s State) bool { return int(s.(intState)) >= 0 },
			},
		},
	}
	res := Check(spec, 100)
	if res.OK {
		t.Fatalf("expected violation on initial state, got OK=true")
	}
	if res.Violation != ViolationInvariant || res.InvariantName != "NonNegative" {
		t.Fatalf("unexpected violation: %+v", res)
	}
	if len(res.Trace) != 1 || res.Trace[0].Action != "INIT" {
		t.Fatalf("expected 1-step INIT trace, got %+v", res.Trace)
	}
}

func TestBFSFindsShortestCounterexample(t *testing.T) {
	// S0 --long1--> L1 --long2--> L2 --long3--> L3 --long4--> BAD
	// S0 --short1-> S1 --short2-> BAD
	adj := map[graphState][]Transition{
		"S0": {
			{Action: "long1", Next: graphState("L1")},
			{Action: "short1", Next: graphState("S1")},
		},
		"L1": {{Action: "long2", Next: graphState("L2")}},
		"L2": {{Action: "long3", Next: graphState("L3")}},
		"L3": {{Action: "long4", Next: graphState("BAD")}},
		"S1": {{Action: "short2", Next: graphState("BAD")}},
	}
	spec := Spec{
		Init: []State{graphState("S0")},
		Next: func(s State) []Transition { return adj[s.(graphState)] },
		Invariants: []Invariant{
			{Name: "NeverBad", Check: func(s State) bool { return s.(graphState) != "BAD" }},
		},
		AllowDeadlock: true,
	}

	res := Check(spec, 100)
	if res.OK || res.Violation != ViolationInvariant || res.InvariantName != "NeverBad" {
		t.Fatalf("expected NeverBad violation, got %+v", res)
	}
	if len(res.Trace) != 3 {
		t.Fatalf("expected shortest trace of length 3 (INIT, short1, short2), got %d: %+v", len(res.Trace), res.Trace)
	}
	if res.Trace[1].Action != "short1" || res.Trace[2].Action != "short2" {
		t.Fatalf("unexpected shortest trace actions: %+v", res.Trace)
	}
}

func TestCycleDeduplicationTerminates(t *testing.T) {
	spec := Spec{
		Init: []State{intState(0)},
		Next: func(s State) []Transition {
			v := int(s.(intState))
			return []Transition{{Action: "incMod4", Next: intState((v + 1) % 4)}}
		},
		Invariants: []Invariant{
			{Name: "InRange", Check: func(s State) bool { v := int(s.(intState)); return v >= 0 && v < 4 }},
		},
	}

	res := Check(spec, 100)
	if !res.OK {
		t.Fatalf("expected OK=true for valid cyclic spec, got %+v", res)
	}
	if res.StatesExplored != 4 {
		t.Fatalf("expected 4 unique states explored, got %d", res.StatesExplored)
	}
}

func TestDeadlockDetectionAndTerminalStates(t *testing.T) {
	baseSpec := Spec{
		Init: []State{graphState("START")},
		Next: func(s State) []Transition {
			if s.(graphState) == "START" {
				return []Transition{{Action: "finish", Next: graphState("HALT")}}
			}
			return nil
		},
	}

	// Deadlock detected when Terminal is nil and AllowDeadlock is false.
	resDeadlock := Check(baseSpec, 100)
	if resDeadlock.OK || resDeadlock.Violation != ViolationDeadlock {
		t.Fatalf("expected ViolationDeadlock, got %+v", resDeadlock)
	}
	if len(resDeadlock.Trace) != 2 || resDeadlock.Trace[1].Action != "finish" {
		t.Fatalf("expected 2-step trace to HALT deadlock, got %+v", resDeadlock.Trace)
	}

	// Valid Terminal state passes.
	termSpec := baseSpec
	termSpec.Terminal = func(s State) bool { return s.(graphState) == "HALT" }
	if res := Check(termSpec, 100); !res.OK {
		t.Fatalf("expected OK=true when HALT is declared Terminal, got %+v", res)
	}

	// AllowDeadlock passes.
	allowSpec := baseSpec
	allowSpec.AllowDeadlock = true
	if res := Check(allowSpec, 100); !res.OK {
		t.Fatalf("expected OK=true when AllowDeadlock=true, got %+v", res)
	}
}

func TestMaxStatesBound(t *testing.T) {
	unbounded := Spec{
		Init: []State{intState(0)},
		Next: func(s State) []Transition {
			return []Transition{{Action: "step", Next: intState(int(s.(intState)) + 1)}}
		},
	}
	res := Check(unbounded, 12)
	if res.OK || res.Violation != ViolationStateLimit {
		t.Fatalf("expected ViolationStateLimit, got %+v", res)
	}
	if res.StatesExplored != 12 {
		t.Fatalf("expected StatesExplored=12, got %d", res.StatesExplored)
	}
}

func assertValidTrace(t *testing.T, spec Spec, trace []TraceStep) {
	t.Helper()
	if len(trace) == 0 {
		t.Fatal("expected non-empty counterexample trace")
	}
	if trace[0].Action != "INIT" || trace[0].State == nil {
		t.Fatalf("expected trace[0] to be INIT with non-nil state, got %+v", trace[0])
	}
	initOK := false
	for _, s := range spec.Init {
		if s != nil && s.Key() == trace[0].State.Key() {
			initOK = true
			break
		}
	}
	if !initOK {
		t.Fatalf("trace[0] state %s is not in spec.Init", trace[0].State.Key())
	}
	for i := 1; i < len(trace); i++ {
		prev := trace[i-1].State
		step := trace[i]
		if step.State == nil {
			t.Fatalf("trace[%d] has nil state", i)
		}
		matched := false
		for _, tr := range spec.Next(prev) {
			if tr.Next != nil && tr.Action == step.Action && tr.Next.Key() == step.State.Key() {
				matched = true
				break
			}
		}
		if !matched {
			t.Fatalf("trace[%d] (%s -> %s) is not a valid transition from %s", i, step.Action, step.State.Key(), prev.Key())
		}
	}
}

func TestBuggyVsFixedLockProtocol(t *testing.T) {
	buggySpec := LockSpec(false)
	resBuggy := Check(buggySpec, 1000)
	if resBuggy.OK || resBuggy.Violation != ViolationInvariant || resBuggy.InvariantName != "MutualExclusion" {
		t.Fatalf("expected MutualExclusion violation on buggy lock, got %+v", resBuggy)
	}
	if len(resBuggy.Trace) < 2 {
		t.Fatalf("expected counterexample trace, got %+v", resBuggy.Trace)
	}
	// Replay counterexample trace from INIT to verify every step is valid and ends in violating state.
	assertValidTrace(t, buggySpec, resBuggy.Trace)
	finalState := resBuggy.Trace[len(resBuggy.Trace)-1].State
	for _, inv := range buggySpec.Invariants {
		if inv.Name == "MutualExclusion" && inv.Check(finalState) {
			t.Fatalf("replayed trace final state %s unexpectedly satisfies MutualExclusion", finalState.Key())
		}
	}

	fixedSpec := LockSpec(true)
	resFixed := Check(fixedSpec, 1000)
	if !resFixed.OK {
		t.Fatalf("expected fixed atomic lock to pass model check, got %+v", resFixed)
	}
	if resFixed.StatesExplored <= 5 {
		t.Fatalf("expected fixed lock to explore > 5 reachable states, got %d", resFixed.StatesExplored)
	}
}

func TestBuggyVsFixedTwoPhaseCommit(t *testing.T) {
	buggy := TwoPhaseCommitSpec(true)
	resBuggy := Check(buggy, 5000)
	if resBuggy.OK || resBuggy.Violation != ViolationInvariant || resBuggy.InvariantName != "Consistency" {
		t.Fatalf("expected Consistency violation when premature abort is allowed, got %+v", resBuggy)
	}
	if len(resBuggy.Trace) < 3 {
		t.Fatalf("expected non-trivial 2PC counterexample trace, got %+v", resBuggy.Trace)
	}
	assertValidTrace(t, buggy, resBuggy.Trace)
	final2PC := resBuggy.Trace[len(resBuggy.Trace)-1].State
	for _, inv := range buggy.Invariants {
		if inv.Name == "Consistency" && inv.Check(final2PC) {
			t.Fatalf("replayed 2PC trace final state %s unexpectedly satisfies Consistency", final2PC.Key())
		}
	}

	fixed := TwoPhaseCommitSpec(false)
	resFixed := Check(fixed, 5000)
	if !resFixed.OK {
		t.Fatalf("expected fixed 2PC protocol to pass with zero deadlocks/violations, got %+v", resFixed)
	}
	if resFixed.StatesExplored == 0 {
		t.Fatalf("expected non-zero state exploration for fixed 2PC")
	}
}

func TestDepth1DeadlockBeatsDepth2Invariant(t *testing.T) {
	// S0 transitions to S1 (which leads to depth-2 invariant violation BAD)
	// and to DEAD (depth-1 deadlock, listed second and with a nil-next transition).
	adj := map[graphState][]Transition{
		"S0": {
			{Action: "to_s1", Next: graphState("S1")},
			{Action: "to_dead", Next: graphState("DEAD")},
		},
		"S1":   {{Action: "to_bad", Next: graphState("BAD")}},
		"DEAD": {{Action: "ignored_nil", Next: nil}},
	}
	spec := Spec{
		Init: []State{graphState("S0")},
		Next: func(s State) []Transition { return adj[s.(graphState)] },
		Invariants: []Invariant{
			{Name: "NeverBad", Check: func(s State) bool { return s.(graphState) != "BAD" }},
		},
	}

	res := Check(spec, 100)
	if res.OK || res.Violation != ViolationDeadlock {
		t.Fatalf("expected depth-1 ViolationDeadlock to beat depth-2 invariant, got %+v", res)
	}
	if len(res.Trace) != 2 || res.Trace[1].Action != "to_dead" || res.Trace[1].State.Key() != "DEAD" {
		t.Fatalf("expected 2-step trace to DEAD, got %+v", res.Trace)
	}
	assertValidTrace(t, spec, res.Trace)
}

func TestMaxStatesZeroAndExactFit(t *testing.T) {
	// Chain 0 -> 1 -> 2 -> 3 -> 4 (5 unique states total).
	spec := Spec{
		Init: []State{intState(0)},
		Next: func(s State) []Transition {
			v := int(s.(intState))
			if v < 4 {
				return []Transition{{Action: "inc", Next: intState(v + 1)}}
			}
			return nil
		},
		Terminal: func(s State) bool { return int(s.(intState)) == 4 },
	}

	// maxStates == 0 means unlimited.
	resUnlimited := Check(spec, 0)
	if !resUnlimited.OK || resUnlimited.StatesExplored != 5 || resUnlimited.MaxDepth != 4 {
		t.Fatalf("expected unlimited check to explore 5 states at MaxDepth=4, got %+v", resUnlimited)
	}

	// Exact fit maxStates == 5 must succeed.
	resExact := Check(spec, 5)
	if !resExact.OK || resExact.StatesExplored != 5 || resExact.MaxDepth != 4 {
		t.Fatalf("expected exact-fit maxStates=5 to pass, got %+v", resExact)
	}

	// maxStates == 4 must hit state limit.
	resLimit := Check(spec, 4)
	if resLimit.OK || resLimit.Violation != ViolationStateLimit || resLimit.StatesExplored != 4 {
		t.Fatalf("expected maxStates=4 to hit state limit, got %+v", resLimit)
	}
}

func TestMultiInitAndMaxDepth(t *testing.T) {
	adj := map[graphState][]Transition{
		"A0": {{Action: "a1", Next: graphState("A1")}},
		"A1": {{Action: "a2", Next: graphState("A2")}},
		"A2": {{Action: "a3", Next: graphState("A3")}},
		"B0": {{Action: "b1", Next: graphState("B1")}},
	}
	spec := Spec{
		// Includes duplicate A0 init state to verify deduplication.
		Init: []State{graphState("A0"), graphState("B0"), graphState("A0")},
		Next: func(s State) []Transition { return adj[s.(graphState)] },
		Terminal: func(s State) bool {
			k := s.Key()
			return k == "A3" || k == "B1"
		},
	}

	res := Check(spec, 100)
	if !res.OK {
		t.Fatalf("expected OK=true for multi-init spec, got %+v", res)
	}
	if res.StatesExplored != 6 {
		t.Fatalf("expected 6 unique states explored, got %d", res.StatesExplored)
	}
	if res.MaxDepth != 3 {
		t.Fatalf("expected MaxDepth=3, got %d", res.MaxDepth)
	}
}
