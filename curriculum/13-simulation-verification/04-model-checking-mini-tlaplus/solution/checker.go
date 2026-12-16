package modelchecker

import "fmt"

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

type bfsNode struct {
	state  State
	action string
	parent int
	depth  int
}

func buildTrace(nodes []bfsNode, idx int) []TraceStep {
	var rev []TraceStep
	for cur := idx; cur >= 0; cur = nodes[cur].parent {
		rev = append(rev, TraceStep{
			Action: nodes[cur].action,
			State:  nodes[cur].state,
		})
	}
	trace := make([]TraceStep, len(rev))
	for i := range rev {
		trace[i] = rev[len(rev)-1-i]
	}
	return trace
}

func firstViolatedInvariant(invs []Invariant, s State) (string, bool) {
	for _, inv := range invs {
		if inv.Check != nil && !inv.Check(s) {
			return inv.Name, true
		}
	}
	return "", false
}

// Check performs exhaustive BFS state-space exploration on spec up to maxStates unique states
// (unlimited if maxStates <= 0) and returns the shortest counterexample trace on any failure.
func Check(spec Spec, maxStates int) CheckResult {
	visited := make(map[string]bool)
	var nodes []bfsNode
	var queue []int
	maxDepth := 0

	for _, initState := range spec.Init {
		if initState == nil {
			continue
		}
		k := initState.Key()
		if visited[k] {
			continue
		}
		if maxStates > 0 && len(visited) >= maxStates {
			return CheckResult{
				OK:             false,
				StatesExplored: len(visited),
				MaxDepth:       maxDepth,
				Violation:      ViolationStateLimit,
			}
		}
		visited[k] = true
		idx := len(nodes)
		nodes = append(nodes, bfsNode{
			state:  initState,
			action: "INIT",
			parent: -1,
			depth:  0,
		})
		queue = append(queue, idx)
	}

	for head := 0; head < len(queue); head++ {
		curIdx := queue[head]
		cur := nodes[curIdx]
		if cur.depth > maxDepth {
			maxDepth = cur.depth
		}

		if name, bad := firstViolatedInvariant(spec.Invariants, cur.state); bad {
			return CheckResult{
				OK:             false,
				StatesExplored: len(visited),
				MaxDepth:       maxDepth,
				Violation:      ViolationInvariant,
				InvariantName:  name,
				Trace:          buildTrace(nodes, curIdx),
			}
		}

		var validTransitions []Transition
		if spec.Next != nil {
			for _, tr := range spec.Next(cur.state) {
				if tr.Next != nil {
					validTransitions = append(validTransitions, tr)
				}
			}
		}
		if len(validTransitions) == 0 {
			isTerminal := spec.Terminal != nil && spec.Terminal(cur.state)
			if !spec.AllowDeadlock && !isTerminal {
				return CheckResult{
					OK:             false,
					StatesExplored: len(visited),
					MaxDepth:       maxDepth,
					Violation:      ViolationDeadlock,
					Trace:          buildTrace(nodes, curIdx),
				}
			}
			continue
		}

		for _, tr := range validTransitions {
			k := tr.Next.Key()
			if visited[k] {
				continue
			}
			if maxStates > 0 && len(visited) >= maxStates {
				return CheckResult{
					OK:             false,
					StatesExplored: len(visited),
					MaxDepth:       maxDepth,
					Violation:      ViolationStateLimit,
					Trace:          buildTrace(nodes, curIdx),
				}
			}
			visited[k] = true
			childIdx := len(nodes)
			nodes = append(nodes, bfsNode{
				state:  tr.Next,
				action: tr.Action,
				parent: curIdx,
				depth:  cur.depth + 1,
			})
			queue = append(queue, childIdx)
		}
	}

	return CheckResult{
		OK:             true,
		StatesExplored: len(visited),
		MaxDepth:       maxDepth,
		Violation:      ViolationNone,
	}
}

type lockState struct {
	pc   [2]string
	lock int
}

func (s lockState) Key() string {
	return fmt.Sprintf("%s|%s|%d", s.pc[0], s.pc[1], s.lock)
}

// LockSpec models two nodes competing for a shared lock.
// When atomicAcquire is false, nodes check (lock == -1) and write (lock = id) in two separate steps.
// When atomicAcquire is true, checking and acquiring happen atomically in one transition.
func LockSpec(atomicAcquire bool) Spec {
	return Spec{
		Init: []State{lockState{pc: [2]string{"Idle", "Idle"}, lock: -1}},
		Next: func(raw State) []Transition {
			s := raw.(lockState)
			var out []Transition
			for i := 0; i < 2; i++ {
				switch s.pc[i] {
				case "Idle":
					ns := s
					ns.pc[i] = "Try"
					out = append(out, Transition{Action: fmt.Sprintf("N%d_WantCS", i), Next: ns})
				case "Try":
					if s.lock == -1 {
						if atomicAcquire {
							ns := s
							ns.pc[i] = "CS"
							ns.lock = i
							out = append(out, Transition{Action: fmt.Sprintf("N%d_AcquireCAS", i), Next: ns})
						} else {
							ns := s
							ns.pc[i] = "ReadFree"
							out = append(out, Transition{Action: fmt.Sprintf("N%d_ReadFree", i), Next: ns})
						}
					}
				case "ReadFree":
					ns := s
					ns.pc[i] = "CS"
					ns.lock = i
					out = append(out, Transition{Action: fmt.Sprintf("N%d_Acquire", i), Next: ns})
				case "CS":
					ns := s
					ns.pc[i] = "Idle"
					ns.lock = -1
					out = append(out, Transition{Action: fmt.Sprintf("N%d_Release", i), Next: ns})
				}
			}
			return out
		},
		Invariants: []Invariant{
			{
				Name: "MutualExclusion",
				Check: func(raw State) bool {
					s := raw.(lockState)
					return !(s.pc[0] == "CS" && s.pc[1] == "CS")
				},
			},
		},
	}
}

type tpcState struct {
	coord string
	rm    [2]string
}

func (s tpcState) Key() string {
	return fmt.Sprintf("%s|%s|%s", s.coord, s.rm[0], s.rm[1])
}

// TwoPhaseCommitSpec models a coordinator and two resource managers.
// When allowPrematureAbort is true, a Prepared RM can unilaterally abort, violating Consistency.
// When allowPrematureAbort is false, Prepared RMs must honor the coordinator's decision.
func TwoPhaseCommitSpec(allowPrematureAbort bool) Spec {
	return Spec{
		Init: []State{tpcState{coord: "Init", rm: [2]string{"Working", "Working"}}},
		Next: func(raw State) []Transition {
			s := raw.(tpcState)
			var out []Transition

			if s.coord == "Init" {
				ns := s
				ns.coord = "Preparing"
				out = append(out, Transition{Action: "Coord_SendPrepare", Next: ns})
			}

			if s.coord == "Preparing" {
				if s.rm[0] == "Prepared" && s.rm[1] == "Prepared" {
					ns := s
					ns.coord = "Committed"
					out = append(out, Transition{Action: "Coord_Commit", Next: ns})
				}
				if s.rm[0] == "Aborted" || s.rm[1] == "Aborted" {
					ns := s
					ns.coord = "Aborted"
					out = append(out, Transition{Action: "Coord_Abort", Next: ns})
				}
			}

			for i := 0; i < 2; i++ {
				switch s.rm[i] {
				case "Working":
					if s.coord == "Preparing" {
						p := s
						p.rm[i] = "Prepared"
						out = append(out, Transition{Action: fmt.Sprintf("RM%d_Prepare", i), Next: p})
					}
					if s.coord == "Preparing" || s.coord == "Aborted" {
						a := s
						a.rm[i] = "Aborted"
						out = append(out, Transition{Action: fmt.Sprintf("RM%d_Abort", i), Next: a})
					}
				case "Prepared":
					if s.coord == "Committed" {
						c := s
						c.rm[i] = "Committed"
						out = append(out, Transition{Action: fmt.Sprintf("RM%d_Commit", i), Next: c})
					}
					if s.coord == "Aborted" {
						a := s
						a.rm[i] = "Aborted"
						out = append(out, Transition{Action: fmt.Sprintf("RM%d_Abort", i), Next: a})
					}
					if allowPrematureAbort {
						a := s
						a.rm[i] = "Aborted"
						out = append(out, Transition{Action: fmt.Sprintf("RM%d_PrematureAbort", i), Next: a})
					}
				}
			}
			return out
		},
		Terminal: func(raw State) bool {
			s := raw.(tpcState)
			return (s.rm[0] == "Committed" && s.rm[1] == "Committed") ||
				(s.rm[0] == "Aborted" && s.rm[1] == "Aborted")
		},
		Invariants: []Invariant{
			{
				Name: "Consistency",
				Check: func(raw State) bool {
					s := raw.(tpcState)
					return !((s.rm[0] == "Committed" && s.rm[1] == "Aborted") ||
						(s.rm[0] == "Aborted" && s.rm[1] == "Committed"))
				},
			},
		},
	}
}
