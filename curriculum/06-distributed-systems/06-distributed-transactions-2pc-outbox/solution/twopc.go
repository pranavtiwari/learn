package twopc

import (
	"errors"
	"fmt"
	"sort"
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
// exported for tests; the per-transaction maps model the participant WAL:
// a real implementation fsyncs the prepare record before voting yes, and
// the outcome is replayed from that log after a crash.
type MemParticipant struct {
	Data       map[string][]byte
	AppliedLog []string

	mu             sync.Mutex
	prepared       map[string][]Op
	committed      map[string]bool
	aborted        map[string]bool
	lockedKeys     map[string]string
	failPrepare    bool
	failNextCommit bool
}

func NewMemParticipant() *MemParticipant {
	p := &MemParticipant{Data: map[string][]byte{}}
	p.initLocked()
	return p
}

// initLocked lazily initializes maps so a zero-value MemParticipant works.
func (p *MemParticipant) initLocked() {
	if p.Data == nil {
		p.Data = map[string][]byte{}
	}
	if p.prepared == nil {
		p.prepared = map[string][]Op{}
	}
	if p.committed == nil {
		p.committed = map[string]bool{}
	}
	if p.aborted == nil {
		p.aborted = map[string]bool{}
	}
	if p.lockedKeys == nil {
		p.lockedKeys = map[string]string{}
	}
}

// SetFailPrepare makes every subsequent Prepare vote no (and record aborted).
func (p *MemParticipant) SetFailPrepare(v bool) {
	p.mu.Lock()
	defer p.mu.Unlock()
	p.failPrepare = v
}

// FailNextCommit makes the next Commit call fail once, without applying any
// ops or changing state (the participant stays prepared). It models a crash
// or transient failure between the coordinator's decision and application.
func (p *MemParticipant) FailNextCommit() {
	p.mu.Lock()
	defer p.mu.Unlock()
	p.failNextCommit = true
}

func cloneOps(ops []Op) []Op {
	out := make([]Op, len(ops))
	for i, op := range ops {
		out[i] = Op{Key: op.Key, Value: append([]byte(nil), op.Value...)}
	}
	return out
}

// Prepare votes yes (storing a copy of ops) unless failPrepare is set or the
// transaction was already aborted. Re-preparing is idempotent: an already
// prepared (or committed) transaction votes yes again without changing ops.
func (p *MemParticipant) Prepare(xid string, ops []Op) bool {
	p.mu.Lock()
	defer p.mu.Unlock()
	p.initLocked()
	if p.committed[xid] {
		return true
	}
	if p.aborted[xid] {
		return false
	}
	if _, ok := p.prepared[xid]; ok {
		return true
	}
	if p.failPrepare {
		p.aborted[xid] = true
		return false
	}
	for _, op := range ops {
		if holder, locked := p.lockedKeys[op.Key]; locked && holder != xid {
			p.aborted[xid] = true
			return false
		}
	}
	for _, op := range ops {
		p.lockedKeys[op.Key] = xid
	}
	p.prepared[xid] = cloneOps(ops)
	return true
}

func (p *MemParticipant) releaseLocksLocked(xid string) {
	for k, holder := range p.lockedKeys {
		if holder == xid {
			delete(p.lockedKeys, k)
		}
	}
}

// Commit applies the prepared ops exactly once and records xid in
// AppliedLog. It is idempotent: committing an already-committed xid is a
// no-op success. Committing an unknown xid is an error.
func (p *MemParticipant) Commit(xid string) error {
	p.mu.Lock()
	defer p.mu.Unlock()
	p.initLocked()
	if p.committed[xid] {
		return nil
	}
	if p.failNextCommit {
		p.failNextCommit = false
		return fmt.Errorf("twopc: injected commit failure for %q", xid)
	}
	ops, ok := p.prepared[xid]
	if !ok {
		return fmt.Errorf("twopc: commit %q: transaction not prepared", xid)
	}
	for _, op := range ops {
		p.Data[op.Key] = append([]byte(nil), op.Value...)
	}
	p.committed[xid] = true
	delete(p.prepared, xid)
	delete(p.aborted, xid)
	p.releaseLocksLocked(xid)
	p.AppliedLog = append(p.AppliedLog, xid)
	return nil
}

// Rollback discards any prepared ops and records the abort. It is
// idempotent and never undoes an already-committed transaction.
func (p *MemParticipant) Rollback(xid string) error {
	p.mu.Lock()
	defer p.mu.Unlock()
	p.initLocked()
	if p.committed[xid] {
		return nil
	}
	delete(p.prepared, xid)
	p.releaseLocksLocked(xid)
	p.aborted[xid] = true
	return nil
}

// Status reports committed > prepared > aborted > unknown.
func (p *MemParticipant) Status(xid string) TxState {
	p.mu.Lock()
	defer p.mu.Unlock()
	p.initLocked()
	switch {
	case p.committed[xid]:
		return StateCommitted
	case p.prepared[xid] != nil:
		return StatePrepared
	case p.aborted[xid]:
		return StateAborted
	default:
		return StateUnknown
	}
}

// Get returns a copy of the committed value for key.
func (p *MemParticipant) Get(key string) ([]byte, bool) {
	p.mu.Lock()
	defer p.mu.Unlock()
	p.initLocked()
	v, ok := p.Data[key]
	if !ok {
		return nil, false
	}
	return append([]byte(nil), v...), true
}

var _ Participant = (*MemParticipant)(nil)

// LogRecord is one durable coordinator-WAL entry. Type is "prepare",
// "commit", or "abort".
type LogRecord struct {
	Type         string
	XID          string
	Participants []string
}

// Coordinator drives 2PC. Log is its WAL (an in-memory append-only slice
// here): the commit/abort decision is appended and durable BEFORE any
// participant is told the outcome, which is what makes recovery possible.
// Tests simulate a coordinator crash by discarding the Coordinator object
// and recovering from a LogCopy().
type Coordinator struct {
	Log []LogRecord

	mu sync.Mutex
}

func NewCoordinator() *Coordinator { return &Coordinator{} }

// LogCopy returns a deep copy of the WAL.
func (c *Coordinator) LogCopy() []LogRecord {
	c.mu.Lock()
	defer c.mu.Unlock()
	out := make([]LogRecord, len(c.Log))
	for i, r := range c.Log {
		out[i] = LogRecord{Type: r.Type, XID: r.XID, Participants: append([]string(nil), r.Participants...)}
	}
	return out
}

// appendRecord durably appends one WAL record (mutex-protected).
func (c *Coordinator) appendRecord(typ, xid string, names []string) {
	c.mu.Lock()
	defer c.mu.Unlock()
	c.Log = append(c.Log, LogRecord{Type: typ, XID: xid, Participants: append([]string(nil), names...)})
}

func sortedNames(parts map[string]Participant) []string {
	names := make([]string, 0, len(parts))
	for n := range parts {
		names = append(names, n)
	}
	sort.Strings(names)
	return names
}

// Execute runs prepare -> vote -> durable decision -> commit/abort for xid.
//
// Invariants:
//   - The prepare record (with sorted participant names) is logged first.
//   - Any "no" vote logs an abort record, rolls back every participant
//     (best effort) and returns ErrAborted.
//   - On unanimous yes the commit record is logged BEFORE applying commits.
//     If a participant's Commit fails, the remaining participants are still
//     committed and the first error (wrapped) is returned: the decision
//     stands and Recover can finish the job from the WAL.
func (c *Coordinator) Execute(xid string, parts map[string]Participant, ops []Op) error {
	names := sortedNames(parts)
	c.appendRecord("prepare", xid, names)

	for _, name := range names {
		if !parts[name].Prepare(xid, ops) {
			c.appendRecord("abort", xid, names)
			for _, n := range names {
				_ = parts[n].Rollback(xid)
			}
			return ErrAborted
		}
	}

	// Decision durable BEFORE anyone applies it: this one line is the
	// whole crash-safety argument for 2PC.
	c.appendRecord("commit", xid, names)

	var firstErr error
	for _, name := range names {
		if err := parts[name].Commit(xid); err != nil && firstErr == nil {
			firstErr = fmt.Errorf("twopc: commit %q on %q: %w", xid, name, err)
		}
	}
	return firstErr
}

// ExecuteWithOutbox commits via Execute and records ev in the outbox whenever
// the durable commit decision was reached (i.e., err is nil OR a transient
// Phase-2 Commit error after logging "commit", which Recover will finish).
// Only an aborted transaction (ErrAborted) skips the outbox.
func (c *Coordinator) ExecuteWithOutbox(xid string, parts map[string]Participant, ops []Op, outbox *Outbox, ev OutboxEvent) error {
	err := c.Execute(xid, parts, ops)
	if errors.Is(err, ErrAborted) {
		return err
	}
	if outbox != nil {
		outbox.Add(ev)
	}
	return err
}

// RecoveryReport summarises Recover: the decided xids (sorted) and the
// number of participant actions (commits/rollbacks) it had to perform.
type RecoveryReport struct {
	CommittedXIDs []string
	AbortedXIDs   []string
	Actions       int
}

// Recover rebuilds each transaction's decision from the last commit/abort
// record per xid in log (a prepare-only xid is aborted: the coordinator
// died in the blocking window before deciding, and participants in the
// prepared state must be rolled back rather than left blocked forever).
// It then finishes the decision on every named participant present in
// parts: commit-decided xids are committed wherever not already committed,
// abort-decided/prepared-only xids are rolled back wherever still prepared.
//
// Participants named in the log but missing from parts are skipped
// silently; a failed finish-action simply is not counted in Actions and a
// later Recover can retry it (all finish-actions are idempotent).
func Recover(log []LogRecord, parts map[string]Participant) RecoveryReport {
	decision := map[string]string{}            // xid -> "commit" | "abort"
	namesByXID := map[string]map[string]bool{} // xid -> participant names
	var xids []string
	seen := map[string]bool{}

	for _, rec := range log {
		if !seen[rec.XID] {
			seen[rec.XID] = true
			xids = append(xids, rec.XID)
		}
		if rec.Type == "commit" || rec.Type == "abort" {
			decision[rec.XID] = rec.Type // last decision record wins
		}
		if namesByXID[rec.XID] == nil {
			namesByXID[rec.XID] = map[string]bool{}
		}
		for _, n := range rec.Participants {
			namesByXID[rec.XID][n] = true
		}
	}
	sort.Strings(xids)

	rep := RecoveryReport{CommittedXIDs: []string{}, AbortedXIDs: []string{}}
	for _, xid := range xids {
		names := make([]string, 0, len(namesByXID[xid]))
		for n := range namesByXID[xid] {
			names = append(names, n)
		}
		sort.Strings(names)

		if decision[xid] == "commit" {
			rep.CommittedXIDs = append(rep.CommittedXIDs, xid)
			for _, name := range names {
				p, ok := parts[name]
				if !ok {
					continue
				}
				if p.Status(xid) != StateCommitted {
					if err := p.Commit(xid); err == nil {
						rep.Actions++
					}
				}
			}
		} else {
			// Explicit abort, or prepare-only (no decision): roll back.
			rep.AbortedXIDs = append(rep.AbortedXIDs, xid)
			for _, name := range names {
				p, ok := parts[name]
				if !ok {
					continue
				}
				if p.Status(xid) == StatePrepared {
					if err := p.Rollback(xid); err == nil {
						rep.Actions++
					}
				}
			}
		}
	}
	sort.Strings(rep.CommittedXIDs)
	sort.Strings(rep.AbortedXIDs)
	return rep
}

// OutboxEvent is a message to publish after commit.
type OutboxEvent struct {
	ID      string
	Topic   string
	Payload []byte
	Sent    bool
}

// Outbox is the transactional outbox table. In a real system rows are
// inserted in the same local transaction as the business writes, so the
// event exists iff the state change committed; here Add stands for that
// atomic insert. Events are deep-copied in and out.
type Outbox struct {
	mu      sync.Mutex
	relayMu sync.Mutex
	events  []OutboxEvent
}

func NewOutbox() *Outbox { return &Outbox{} }

func cloneEvent(ev OutboxEvent) OutboxEvent {
	ev.Payload = append([]byte(nil), ev.Payload...)
	return ev
}

// Add appends a copy of ev with Sent forced to false.
func (o *Outbox) Add(ev OutboxEvent) {
	o.mu.Lock()
	defer o.mu.Unlock()
	ev = cloneEvent(ev)
	ev.Sent = false
	o.events = append(o.events, ev)
}

// Pending returns unsent events (copies) in insertion order.
func (o *Outbox) Pending() []OutboxEvent {
	o.mu.Lock()
	defer o.mu.Unlock()
	out := []OutboxEvent{}
	for _, ev := range o.events {
		if !ev.Sent {
			out = append(out, cloneEvent(ev))
		}
	}
	return out
}

// MarkSent flags the (first) event with id as sent; false if not found.
func (o *Outbox) MarkSent(id string) bool {
	o.mu.Lock()
	defer o.mu.Unlock()
	for i := range o.events {
		if o.events[i].ID == id && !o.events[i].Sent {
			o.events[i].Sent = true
			return true
		}
	}
	return false
}

func (o *Outbox) Len() int {
	o.mu.Lock()
	defer o.mu.Unlock()
	return len(o.events)
}

// Relay publishes pending events in insertion order, marking each sent only
// after publish succeeds. It stops at the first failure and returns how
// many were sent plus that error, leaving the rest pending. Delivery is
// therefore at-least-once: if publish succeeded downstream but its ack was
// lost, the next Relay republishes (duplicates are the consumer's problem
// to deduplicate by event ID).
func (o *Outbox) Relay(publish func(topic string, payload []byte) error) (sent int, err error) {
	o.relayMu.Lock()
	defer o.relayMu.Unlock()
	for _, ev := range o.Pending() {
		if err := publish(ev.Topic, append([]byte(nil), ev.Payload...)); err != nil {
			return sent, err
		}
		o.MarkSent(ev.ID)
		sent++
	}
	return sent, nil
}

// SagaStep is one forward action plus its compensating action. A nil
// Action is a no-op success; a nil Compensate is skipped during rollback.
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

// Unwrap allows errors.Is / errors.As to match the underlying step failure.
func (e *SagaError) Unwrap() error {
	if e == nil {
		return nil
	}
	return e.Err
}

// RunSaga runs steps in order. On failure at step i it compensates the
// completed steps i-1..0 in reverse order (compensations are defensive,
// best-effort: their errors are collected, not fatal) and returns a
// *SagaError naming the failed step. Full success returns nil.
func RunSaga(steps []SagaStep) error {
	for i, step := range steps {
		if step.Action == nil {
			continue
		}
		if err := step.Action(); err != nil {
			se := &SagaError{FailedStep: step.Name, Err: err}
			for j := i - 1; j >= 0; j-- {
				comp := steps[j].Compensate
				if comp == nil {
					continue
				}
				if cerr := comp(); cerr != nil {
					se.CompensationErrors = append(se.CompensationErrors, cerr)
				}
			}
			return se
		}
	}
	return nil
}
