// Package lincheck is a Porcupine-style linearizability checker for
// key-value register histories, plus a recorder harness for capturing
// concurrent histories from a live register.
package lincheck

import (
	"errors"
	"fmt"
	"sort"
	"strconv"
	"strings"
	"sync"
)

// ErrNotImplemented is returned by unimplemented starter stubs.
var ErrNotImplemented = errors.New("lincheck: not implemented")

// OpKind distinguishes reads from writes in a history.
type OpKind int

const (
	OpRead OpKind = iota
	OpWrite
)

// String returns "read", "write", or "unknown".
func (k OpKind) String() string {
	switch k {
	case OpRead:
		return "read"
	case OpWrite:
		return "write"
	default:
		return "unknown"
	}
}

// Op is one recorded operation interval. For a read, Value is the observed
// value; for a write, Value is the value written. Start and End are logical
// timestamps with Start < End.
type Op struct {
	ID    int
	Kind  OpKind
	Key   string
	Value int
	Start int
	End   int
}

// ValidateHistory checks unique IDs, Start < End, and valid kinds.
// An empty history is valid.
func ValidateHistory(ops []Op) error {
	seen := make(map[int]bool, len(ops))
	for _, op := range ops {
		if op.Kind != OpRead && op.Kind != OpWrite {
			return fmt.Errorf("lincheck: op %d: invalid kind %d", op.ID, int(op.Kind))
		}
		if op.Start >= op.End {
			return fmt.Errorf("lincheck: op %d: Start (%d) must be < End (%d)", op.ID, op.Start, op.End)
		}
		if seen[op.ID] {
			return fmt.Errorf("lincheck: duplicate op ID %d", op.ID)
		}
		seen[op.ID] = true
	}
	return nil
}

// CheckLinearizable reports whether ops is linearizable against the
// sequential key-value register spec (initial value 0 for every key).
//
// It runs a Wing-Gong style backtracking search: state is the set of
// placed operations plus the model map; only operations whose real-time
// predecessors are all placed may be placed next; failed states are
// memoized. Candidates are tried in deterministic order (by End, then ID).
//
// Invalid histories return (false, nil) without searching. An empty
// history returns (true, []Op{}). On success the returned slice is a
// witness: a copy of the ops in linearization order.
func CheckLinearizable(ops []Op) (bool, []Op) {
	if err := ValidateHistory(ops); err != nil {
		return false, nil
	}
	n := len(ops)
	if n == 0 {
		return true, []Op{}
	}

	// Real-time predecessors: j precedes i iff ops[j].End <= ops[i].Start.
	preds := make([][]int, n)
	for i := range ops {
		for j := range ops {
			if i != j && ops[j].End <= ops[i].Start {
				preds[i] = append(preds[i], j)
			}
		}
	}

	// Deterministic candidate order: by End, then ID.
	order := make([]int, n)
	for i := range order {
		order[i] = i
	}
	sort.Slice(order, func(a, b int) bool {
		if ops[order[a]].End != ops[order[b]].End {
			return ops[order[a]].End < ops[order[b]].End
		}
		return ops[order[a]].ID < ops[order[b]].ID
	})

	// Sorted set of all keys, for canonical memo encoding.
	keySet := make(map[string]bool)
	for _, op := range ops {
		keySet[op.Key] = true
	}
	keys := make([]string, 0, len(keySet))
	for k := range keySet {
		keys = append(keys, k)
	}
	sort.Strings(keys)

	done := make([]bool, n)
	model := make(map[string]int)
	path := make([]Op, 0, n)
	failed := make(map[string]bool)

	encode := func() string {
		var b strings.Builder
		for _, d := range done {
			if d {
				b.WriteByte('1')
			} else {
				b.WriteByte('0')
			}
		}
		b.WriteByte('|')
		for _, k := range keys {
			b.WriteString(k)
			b.WriteByte('=')
			b.WriteString(strconv.Itoa(model[k])) // absent key == initial 0
			b.WriteByte(',')
		}
		return b.String()
	}

	var dfs func() bool
	dfs = func() bool {
		if len(path) == n {
			return true
		}
		key := encode()
		if failed[key] {
			return false
		}
		for _, idx := range order {
			if done[idx] {
				continue
			}
			available := true
			for _, p := range preds[idx] {
				if !done[p] {
					available = false
					break
				}
			}
			if !available {
				continue
			}
			op := ops[idx]
			done[idx] = true
			path = append(path, op)
			placed := false
			switch op.Kind {
			case OpRead:
				if model[op.Key] == op.Value {
					placed = dfs()
				}
			case OpWrite:
				old, existed := model[op.Key]
				model[op.Key] = op.Value
				placed = dfs()
				if existed {
					model[op.Key] = old
				} else {
					delete(model, op.Key)
				}
			}
			if placed {
				return true
			}
			path = path[:len(path)-1]
			done[idx] = false
		}
		failed[key] = true
		return false
	}

	if dfs() {
		witness := make([]Op, len(path))
		copy(witness, path)
		return true, witness
	}
	return false, nil
}

// IsLinearizable is a convenience wrapper over CheckLinearizable.
func IsLinearizable(ops []Op) bool {
	ok, _ := CheckLinearizable(ops)
	return ok
}

// LinearizationValid independently verifies a witness: order must be a
// permutation of ops (by ID, with full op equality), respect real-time
// precedence, and satisfy the sequential spec when simulated directly.
// It intentionally shares no search logic with CheckLinearizable.
func LinearizationValid(ops []Op, order []Op) bool {
	if err := ValidateHistory(ops); err != nil {
		return false
	}
	if len(order) != len(ops) {
		return false
	}
	byID := make(map[int]Op, len(ops))
	for _, op := range ops {
		byID[op.ID] = op
	}
	pos := make(map[int]int, len(order))
	for i, op := range order {
		want, ok := byID[op.ID]
		if !ok || want != op {
			return false
		}
		if _, dup := pos[op.ID]; dup {
			return false
		}
		pos[op.ID] = i
	}
	// permuted length + all IDs present & unique => permutation.
	for _, op := range ops {
		if _, ok := pos[op.ID]; !ok {
			return false
		}
	}
	// Precedence: a precedes b (a.End <= b.Start) => a placed before b.
	for _, a := range ops {
		for _, b := range ops {
			if a.ID != b.ID && a.End <= b.Start && pos[a.ID] > pos[b.ID] {
				return false
			}
		}
	}
	// Straightforward sequential simulation.
	model := make(map[string]int)
	for _, op := range order {
		switch op.Kind {
		case OpRead:
			if model[op.Key] != op.Value {
				return false
			}
		case OpWrite:
			model[op.Key] = op.Value
		default:
			return false
		}
	}
	return true
}

// Register is a mutex-guarded single-key register.
type Register struct {
	mu    sync.Mutex
	value int
}

// NewRegister returns a Register holding initial.
func NewRegister(initial int) *Register {
	return &Register{value: initial}
}

// Read returns the current value.
func (r *Register) Read() int {
	r.mu.Lock()
	defer r.mu.Unlock()
	return r.value
}

// Write sets the current value.
func (r *Register) Write(v int) {
	r.mu.Lock()
	defer r.mu.Unlock()
	r.value = v
}

// Recorder records operation intervals around calls on a Register.
// The recorded key is "x". Concurrent goroutines produce overlapping
// intervals naturally because the register call happens outside rec.mu.
type Recorder struct {
	mu     sync.Mutex
	nextID int
	clock  int
	ops    []Op
}

// NewRecorder returns an empty Recorder.
func NewRecorder() *Recorder {
	return &Recorder{}
}

// recorderKey is the single key recorded for Register operations.
const recorderKey = "x"

// Read invokes reg.Read() and records the interval, returning the value read.
func (rec *Recorder) Read(reg *Register) int {
	rec.mu.Lock()
	id := rec.nextID
	rec.nextID++
	start := rec.clock
	rec.clock++
	rec.mu.Unlock()

	v := reg.Read()

	rec.mu.Lock()
	end := rec.clock
	rec.clock++
	rec.ops = append(rec.ops, Op{ID: id, Kind: OpRead, Key: recorderKey, Value: v, Start: start, End: end})
	rec.mu.Unlock()
	return v
}

// Write invokes reg.Write(v) and records the interval.
func (rec *Recorder) Write(reg *Register, v int) {
	rec.mu.Lock()
	id := rec.nextID
	rec.nextID++
	start := rec.clock
	rec.clock++
	rec.mu.Unlock()

	reg.Write(v)

	rec.mu.Lock()
	end := rec.clock
	rec.clock++
	rec.ops = append(rec.ops, Op{ID: id, Kind: OpWrite, Key: recorderKey, Value: v, Start: start, End: end})
	rec.mu.Unlock()
}

// History returns a copy of the recorded ops sorted by ID.
func (rec *Recorder) History() []Op {
	rec.mu.Lock()
	defer rec.mu.Unlock()
	out := make([]Op, len(rec.ops))
	copy(out, rec.ops)
	sort.Slice(out, func(i, j int) bool { return out[i].ID < out[j].ID })
	return out
}

// StaleRegister models a nemesis-corrupted replica: when useStale is set,
// reads return a frozen staleValue even after writes complete.
type StaleRegister struct {
	value      int
	staleValue int
	useStale   bool
}

// NewStaleRegister returns a StaleRegister whose value and staleValue are
// both initial.
func NewStaleRegister(initial int) *StaleRegister {
	return &StaleRegister{value: initial, staleValue: initial}
}

// Read returns staleValue if useStale is set, otherwise value.
func (s *StaleRegister) Read() int {
	if s.useStale {
		return s.staleValue
	}
	return s.value
}

// Write sets value (the staleValue is left unchanged).
func (s *StaleRegister) Write(v int) {
	s.value = v
}

// SetStale toggles whether reads serve the stale value.
func (s *StaleRegister) SetStale(b bool) {
	s.useStale = b
}

// SetStaleValue sets the value served while useStale is set.
func (s *StaleRegister) SetStaleValue(v int) {
	s.staleValue = v
}
