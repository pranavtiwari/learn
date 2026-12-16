package twopc

import (
	"errors"
	"fmt"
	"sync"
)

// ErrNotImplemented is returned by every stub in the starter code.
var ErrNotImplemented = errors.New("twopc: not implemented")

// ErrAborted is returned by Coordinator.Execute when any participant votes no.
var ErrAborted = errors.New("twopc: transaction aborted")

// Op is a single key/value write belonging to a transaction.
type Op struct {
	Key   string
	Value []byte
}

// TxState is a participant's durable state for one transaction.
type TxState int

const (
	StateUnknown TxState = iota
	StatePrepared
	StateCommitted
	StateAborted
)

func (s TxState) String() string {
	switch s {
	case StatePrepared:
		return "prepared"
	case StateCommitted:
		return "committed"
	case StateAborted:
		return "aborted"
	default:
		return "unknown"
	}
}

// Participant is one member of a distributed transaction.
type Participant interface {
	Prepare(xid string, ops []Op) bool
	Commit(xid string) error
	Rollback(xid string) error
	Status(xid string) TxState
}

// MemParticipant is an in-memory Participant. Data and AppliedLog are
// exported for tests; the per-transaction maps are WAL-equivalent state:
// in a real system they would be fsynced before Prepare returns true.
type MemParticipant struct {
	Data       map[string][]byte
	AppliedLog []string

	mu             sync.Mutex
	prepared       map[string][]Op
	committed      map[string]bool
	aborted        map[string]bool
	failPrepare    bool
	failNextCommit bool
}

func NewMemParticipant() *MemParticipant {
	return &MemParticipant{
		Data:      map[string][]byte{},
		prepared:  map[string][]Op{},
		committed: map[string]bool{},
		aborted:   map[string]bool{},
	}
}

// SetFailPrepare makes every subsequent Prepare vote no (and record aborted).
func (p *MemParticipant) SetFailPrepare(v bool) { _ = v /* TODO: implement SetFailPrepare */ }

// FailNextCommit makes the next Commit call fail once without applying.
func (p *MemParticipant) FailNextCommit() { /* TODO: implement FailNextCommit */ }

// Prepare votes yes (storing a copy of ops) unless failPrepare is set or the
// transaction was already aborted. Re-preparing is idempotent.
func (p *MemParticipant) Prepare(xid string, ops []Op) bool {
	_, _ = xid, ops
	return false // TODO: implement Prepare
}

// Commit applies the prepared ops exactly once; it is idempotent.
func (p *MemParticipant) Commit(xid string) error {
	_ = xid
	return ErrNotImplemented // TODO: implement Commit
}

// Rollback discards any prepared ops and records the abort; idempotent.
func (p *MemParticipant) Rollback(xid string) error {
	_ = xid
	return ErrNotImplemented // TODO: implement Rollback
}

// Status reports committed > prepared > aborted > unknown.
func (p *MemParticipant) Status(xid string) TxState {
	_ = xid
	return StateUnknown // TODO: implement Status
}

// Get returns a copy of the committed value for key.
func (p *MemParticipant) Get(key string) ([]byte, bool) {
	_ = key
	return nil, false // TODO: implement Get
}

var _ Participant = (*MemParticipant)(nil)

// LogRecord is one durable coordinator-WAL entry. Type is "prepare",
// "commit", or "abort".
type LogRecord struct {
	Type         string
	XID          string
	Participants []string
}

// Coordinator drives 2PC. Log is its WAL (in-memory slice here): the commit
// decision is appended BEFORE any participant is told to commit.
type Coordinator struct {
	Log []LogRecord

	mu sync.Mutex
}

func NewCoordinator() *Coordinator { return &Coordinator{} }

// LogCopy returns a deep copy of the WAL, safe to hand to Recover after
// discarding this coordinator (the crash-simulation in tests).
func (c *Coordinator) LogCopy() []LogRecord { return nil } // TODO: implement LogCopy

// Execute runs prepare -> vote -> durable decision -> commit/abort for xid.
func (c *Coordinator) Execute(xid string, parts map[string]Participant, ops []Op) error {
	_, _, _ = xid, parts, ops
	return ErrNotImplemented // TODO: implement Execute
}

// ExecuteWithOutbox commits via Execute and, only on success, records ev in
// the outbox in the same logical transaction.
func (c *Coordinator) ExecuteWithOutbox(xid string, parts map[string]Participant, ops []Op, outbox *Outbox, ev OutboxEvent) error {
	_, _, _, _, _ = xid, parts, ops, outbox, ev
	return ErrNotImplemented // TODO: implement ExecuteWithOutbox
}

// RecoveryReport summarises Recover: the decided xids (sorted) and the
// number of participant actions (commits/rollbacks) it had to perform.
type RecoveryReport struct {
	CommittedXIDs []string
	AbortedXIDs   []string
	Actions       int
}

// Recover rebuilds each transaction's decision from the WAL's last
// commit/abort record per xid (prepare-only means abort) and finishes it on
// every named participant present in parts. Participants named in the log
// but missing from parts are skipped silently.
func Recover(log []LogRecord, parts map[string]Participant) RecoveryReport {
	_, _ = log, parts
	return RecoveryReport{} // TODO: implement Recover
}

// OutboxEvent is a message to publish after commit.
type OutboxEvent struct {
	ID      string
	Topic   string
	Payload []byte
	Sent    bool
}

// Outbox is the transactional outbox table; events are copied in and out.
type Outbox struct {
	mu     sync.Mutex
	events []OutboxEvent
}

func NewOutbox() *Outbox { return &Outbox{} }

func (o *Outbox) Add(ev OutboxEvent) { _ = ev /* TODO: implement Add */ }

// Pending returns unsent events (copies) in insertion order.
func (o *Outbox) Pending() []OutboxEvent { return nil } // TODO: implement Pending

// MarkSent flags the event with id as sent; false if not found.
func (o *Outbox) MarkSent(id string) bool { _ = id; return false } // TODO: implement MarkSent

func (o *Outbox) Len() int { return 0 } // TODO: implement Len

// Relay publishes pending events in order, marking each sent only after
// publish succeeds, and stops at the first failure.
func (o *Outbox) Relay(publish func(topic string, payload []byte) error) (sent int, err error) {
	_ = publish
	return 0, ErrNotImplemented // TODO: implement Relay
}

// SagaStep is one forward action plus its compensating action.
type SagaStep struct {
	Name       string
	Action     func() error
	Compensate func() error
}

// SagaError reports a failed saga step and any errors from compensation.
type SagaError struct {
	FailedStep         string
	Err                error
	CompensationErrors []error
}

func (e *SagaError) Error() string {
	if e == nil {
		return "<nil>"
	}
	return fmt.Sprintf("saga step %q failed: %v (%d compensation error(s))", e.FailedStep, e.Err, len(e.CompensationErrors))
}

func (e *SagaError) Unwrap() error {
	if e == nil {
		return nil
	}
	return e.Err
}

// RunSaga runs steps in order; on failure at step i it compensates steps
// i-1..0 in reverse order and returns a *SagaError.
func RunSaga(steps []SagaStep) error {
	_ = steps
	return ErrNotImplemented // TODO: implement RunSaga
}
