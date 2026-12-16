// Package lincheck is a Porcupine-style linearizability checker for
// key-value register histories, plus a recorder harness for capturing
// concurrent histories from a live register.
package lincheck

import (
	"errors"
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
	// TODO: implement
	return ErrNotImplemented
}

// CheckLinearizable reports whether ops is linearizable against the
// sequential key-value register spec (initial value 0 for every key).
// Invalid histories return (false, nil). On success the returned slice is
// a witness: the ops in linearization order.
func CheckLinearizable(ops []Op) (bool, []Op) {
	// TODO: implement Wing-Gong style backtracking search.
	return false, nil
}

// IsLinearizable is a convenience wrapper over CheckLinearizable.
func IsLinearizable(ops []Op) bool {
	// TODO: implement
	return false
}

// LinearizationValid independently verifies a witness: order must be a
// permutation of ops, respect real-time precedence, and satisfy the
// sequential spec when simulated directly.
func LinearizationValid(ops []Op, order []Op) bool {
	// TODO: implement
	return false
}

// KVRegister is a single-key integer register observed by a Recorder.
type KVRegister interface {
	Read() int
	Write(v int)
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
	// TODO: implement
	return 0
}

// Write sets the current value.
func (r *Register) Write(v int) {
	// TODO: implement
}

// Recorder records operation intervals around calls on a Register.
// Concurrent goroutines produce overlapping intervals naturally.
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

// Read invokes reg.Read() and records the interval, returning the value read.
func (rec *Recorder) Read(reg KVRegister) int {
	// TODO: implement
	return 0
}

// Write invokes reg.Write(v) and records the interval.
func (rec *Recorder) Write(reg KVRegister, v int) {
	// TODO: implement
}

// History returns a copy of the recorded ops sorted by ID.
func (rec *Recorder) History() []Op {
	// TODO: implement
	return nil
}

// StaleRegister models a nemesis-corrupted replica: when useStale is set,
// reads return a frozen staleValue even after writes complete.
type StaleRegister struct {
	mu         sync.Mutex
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
	// TODO: implement
	return 0
}

// Write sets value (the staleValue is left unchanged).
func (s *StaleRegister) Write(v int) {
	// TODO: implement
}

// SetStale toggles whether reads serve the stale value.
func (s *StaleRegister) SetStale(b bool) {
	// TODO: implement
}

// SetStaleValue sets the value served while useStale is set.
func (s *StaleRegister) SetStaleValue(v int) {
	// TODO: implement
}
