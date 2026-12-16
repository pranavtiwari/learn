package twopc

import (
	"errors"
	"fmt"
	"reflect"
	"strings"
	"sync"
	"testing"
)

func ops(kv ...string) []Op {
	out := make([]Op, 0, len(kv)/2)
	for i := 0; i+1 < len(kv); i += 2 {
		out = append(out, Op{Key: kv[i], Value: []byte(kv[i+1])})
	}
	return out
}

func twoParts() (map[string]Participant, *MemParticipant, *MemParticipant) {
	a, b := NewMemParticipant(), NewMemParticipant()
	return map[string]Participant{"a": a, "b": b}, a, b
}

func TestHappyPath2PC(t *testing.T) {
	parts, a, b := twoParts()
	c := NewCoordinator()
	if err := c.Execute("tx1", parts, ops("k1", "v1", "k2", "v2")); err != nil {
		t.Fatalf("Execute: %v", err)
	}
	for name, p := range map[string]*MemParticipant{"a": a, "b": b} {
		if v, ok := p.Get("k1"); !ok || string(v) != "v1" {
			t.Errorf("%s k1 = %q,%v want v1,true", name, v, ok)
		}
		if v, ok := p.Get("k2"); !ok || string(v) != "v2" {
			t.Errorf("%s k2 = %q,%v want v2,true", name, v, ok)
		}
		if got := p.Status("tx1"); got != StateCommitted {
			t.Errorf("%s Status = %v want committed", name, got)
		}
		if !reflect.DeepEqual(p.AppliedLog, []string{"tx1"}) {
			t.Errorf("%s AppliedLog = %v want [tx1]", name, p.AppliedLog)
		}
	}
	log := c.LogCopy()
	if len(log) != 2 || log[0].Type != "prepare" || log[1].Type != "commit" {
		t.Fatalf("log = %+v want [prepare commit]", log)
	}
	if log[0].XID != "tx1" || !reflect.DeepEqual(log[0].Participants, []string{"a", "b"}) {
		t.Errorf("prepare record = %+v want xid tx1 participants [a b]", log[0])
	}
	if log[1].XID != "tx1" {
		t.Errorf("commit record xid = %q", log[1].XID)
	}
	// LogCopy is a deep copy.
	log[0].Participants[0] = "zzz"
	if c.LogCopy()[0].Participants[0] != "a" {
		t.Error("LogCopy aliased coordinator log")
	}
}

func TestOneParticipantVotesNo(t *testing.T) {
	parts, a, b := twoParts()
	b.SetFailPrepare(true)
	c := NewCoordinator()
	err := c.Execute("tx1", parts, ops("k", "v"))
	if !errors.Is(err, ErrAborted) {
		t.Fatalf("Execute err = %v want ErrAborted", err)
	}
	for name, p := range map[string]*MemParticipant{"a": a, "b": b} {
		if got := p.Status("tx1"); got != StateAborted {
			t.Errorf("%s Status = %v want aborted", name, got)
		}
		if _, ok := p.Get("k"); ok {
			t.Errorf("%s data applied despite abort", name)
		}
		if len(p.AppliedLog) != 0 {
			t.Errorf("%s AppliedLog = %v want empty", name, p.AppliedLog)
		}
	}
	log := c.LogCopy()
	if len(log) != 2 || log[0].Type != "prepare" || log[1].Type != "abort" {
		t.Fatalf("log = %+v want [prepare abort]", log)
	}
}

func TestPrepareIdempotentAndCommitIdempotent(t *testing.T) {
	p := NewMemParticipant()
	if !p.Prepare("tx1", ops("k", "v1")) {
		t.Fatal("first Prepare = false")
	}
	if !p.Prepare("tx1", ops("k", "v2")) {
		t.Fatal("re-Prepare = false, want idempotent true")
	}
	if got := p.Status("tx1"); got != StatePrepared {
		t.Fatalf("Status = %v want prepared", got)
	}
	// Deep-copy: mutating caller slice must not affect stored ops.
	src := ops("x", "orig")
	p2 := NewMemParticipant()
	p2.Prepare("tx9", src)
	src[0].Value[0] = 'X'
	if err := p.Commit("tx1"); err != nil {
		t.Fatalf("Commit: %v", err)
	}
	if err := p.Commit("tx1"); err != nil {
		t.Fatalf("second Commit (idempotent): %v", err)
	}
	if got := p.AppliedLog; !reflect.DeepEqual(got, []string{"tx1"}) {
		t.Errorf("AppliedLog = %v want single [tx1]", got)
	}
	if v, _ := p.Get("k"); string(v) != "v1" {
		t.Errorf("k = %q want v1 (original prepared ops)", v)
	}
	if err := p2.Commit("tx9"); err != nil {
		t.Fatalf("p2 Commit: %v", err)
	}
	if v, _ := p2.Get("x"); string(v) != "orig" {
		t.Errorf("x = %q want orig (deep copy)", v)
	}
	// Commit of unknown xid errors; rollback is idempotent.
	if err := p.Commit("nope"); err == nil {
		t.Error("Commit unknown xid: want error")
	}
	if err := p.Rollback("tx1"); err != nil {
		t.Errorf("Rollback after commit: %v", err)
	}
	if got := p.Status("tx1"); got != StateCommitted {
		t.Errorf("Status after rollback-after-commit = %v want committed", got)
	}
	q := NewMemParticipant()
	q.Prepare("t", ops("k", "v"))
	if err := q.Rollback("t"); err != nil {
		t.Fatalf("Rollback: %v", err)
	}
	if err := q.Rollback("t"); err != nil {
		t.Fatalf("second Rollback: %v", err)
	}
	if got := q.Status("t"); got != StateAborted {
		t.Errorf("Status = %v want aborted", got)
	}
	if q.Prepare("t", ops("k", "v")) {
		t.Error("Prepare after abort = true want false")
	}
	if got := q.Status("never"); got != StateUnknown || got.String() != "unknown" {
		t.Errorf("unknown Status = %v (%q)", got, got.String())
	}
	if StatePrepared.String() != "prepared" || StateCommitted.String() != "committed" || StateAborted.String() != "aborted" {
		t.Error("TxState.String() mismatch")
	}
}

func TestCoordinatorCrashAfterCommitDecisionRecovery(t *testing.T) {
	parts, a, b := twoParts()
	b.FailNextCommit() // b crashes/fails applying the commit decision
	c := NewCoordinator()
	logCopy := func() []LogRecord { return c.LogCopy() }
	err := c.Execute("tx1", parts, ops("k", "v"))
	if err == nil {
		t.Fatal("Execute: want commit error from b")
	}
	if errors.Is(err, ErrAborted) {
		t.Fatalf("Execute err = %v must not be ErrAborted (decision was commit)", err)
	}
	log := logCopy()
	if len(log) != 2 || log[1].Type != "commit" {
		t.Fatalf("log = %+v want commit decision durable before failure", log)
	}
	// a applied, b still prepared (blocking window) — coordinator now "crashes".
	if got := a.Status("tx1"); got != StateCommitted {
		t.Fatalf("a Status = %v want committed", got)
	}
	if got := b.Status("tx1"); got != StatePrepared {
		t.Fatalf("b Status = %v want prepared (blocked)", got)
	}
	c = nil // discard coordinator; recover from WAL copy only
	rep := Recover(log, parts)
	if !reflect.DeepEqual(rep.CommittedXIDs, []string{"tx1"}) {
		t.Errorf("CommittedXIDs = %v", rep.CommittedXIDs)
	}
	if len(rep.AbortedXIDs) != 0 {
		t.Errorf("AbortedXIDs = %v want empty", rep.AbortedXIDs)
	}
	if rep.Actions != 1 {
		t.Errorf("Actions = %d want 1 (only b needed finishing)", rep.Actions)
	}
	if v, ok := b.Get("k"); !ok || string(v) != "v" {
		t.Errorf("b k = %q,%v after recovery want v,true", v, ok)
	}
	if got := b.Status("tx1"); got != StateCommitted {
		t.Errorf("b Status after recovery = %v", got)
	}
	// Recovery is idempotent: running it again performs no actions.
	rep2 := Recover(log, parts)
	if rep2.Actions != 0 {
		t.Errorf("second Recover Actions = %d want 0", rep2.Actions)
	}
	if got := b.AppliedLog; !reflect.DeepEqual(got, []string{"tx1"}) {
		t.Errorf("b AppliedLog = %v want single [tx1]", got)
	}
}

func TestPreparedNoDecisionRecoveryRollsBack(t *testing.T) {
	a := NewMemParticipant()
	if !a.Prepare("tx-blocked", ops("k", "v")) {
		t.Fatal("Prepare = false")
	}
	// Coordinator died after prepare, before any decision record.
	log := []LogRecord{{Type: "prepare", XID: "tx-blocked", Participants: []string{"a"}}}
	rep := Recover(log, map[string]Participant{"a": a})
	if !reflect.DeepEqual(rep.AbortedXIDs, []string{"tx-blocked"}) {
		t.Errorf("AbortedXIDs = %v", rep.AbortedXIDs)
	}
	if rep.Actions != 1 {
		t.Errorf("Actions = %d want 1", rep.Actions)
	}
	if got := a.Status("tx-blocked"); got != StateAborted {
		t.Errorf("Status = %v want aborted", got)
	}
	if _, ok := a.Get("k"); ok {
		t.Error("data present after rollback recovery")
	}
}

func TestAbortDecidedRecoveryIdempotentAndMissingParticipant(t *testing.T) {
	a := NewMemParticipant()
	a.Prepare("tx2", ops("k", "v"))
	// Log also names "ghost", absent from parts: must be skipped silently.
	log := []LogRecord{
		{Type: "prepare", XID: "tx2", Participants: []string{"a", "ghost"}},
		{Type: "abort", XID: "tx2", Participants: []string{"a", "ghost"}},
	}
	rep := Recover(log, map[string]Participant{"a": a})
	if !reflect.DeepEqual(rep.AbortedXIDs, []string{"tx2"}) || rep.Actions != 1 {
		t.Fatalf("report = %+v want AbortedXIDs [tx2] Actions 1", rep)
	}
	rep2 := Recover(log, map[string]Participant{"a": a})
	if rep2.Actions != 0 {
		t.Errorf("second Recover Actions = %d want 0", rep2.Actions)
	}
	// Empty log recovers to an empty (non-nil slices) report.
	empty := Recover(nil, map[string]Participant{})
	if len(empty.CommittedXIDs) != 0 || len(empty.AbortedXIDs) != 0 || empty.Actions != 0 {
		t.Errorf("empty Recover = %+v", empty)
	}
}

func TestOutboxAddPendingMarkSent(t *testing.T) {
	o := NewOutbox()
	o.Add(OutboxEvent{ID: "e1", Topic: "orders", Payload: []byte("p1"), Sent: true})
	o.Add(OutboxEvent{ID: "e2", Topic: "orders", Payload: []byte("p2")})
	if o.Len() != 2 {
		t.Fatalf("Len = %d want 2", o.Len())
	}
	pend := o.Pending()
	if len(pend) != 2 || pend[0].ID != "e1" || pend[1].ID != "e2" {
		t.Fatalf("Pending = %+v want [e1 e2] insertion order", pend)
	}
	if pend[0].Sent {
		t.Error("Add must force Sent=false")
	}
	pend[0].Payload[0] = 'X' // copies out: stored row unchanged
	if got := string(o.Pending()[0].Payload); got != "p1" {
		t.Errorf("stored payload mutated via Pending copy: %q", got)
	}
	if !o.MarkSent("e1") {
		t.Error("MarkSent(e1) = false")
	}
	if o.MarkSent("missing") {
		t.Error("MarkSent(missing) = true want false")
	}
	pend = o.Pending()
	if len(pend) != 1 || pend[0].ID != "e2" {
		t.Fatalf("Pending after MarkSent = %+v want [e2]", pend)
	}
}

func TestOutboxRelayStopsAtFailureAndRetries(t *testing.T) {
	o := NewOutbox()
	for _, id := range []string{"e1", "e2", "e3"} {
		o.Add(OutboxEvent{ID: id, Topic: "t", Payload: []byte(id)})
	}
	var published []string
	calls := 0
	flaky := func(topic string, payload []byte) error {
		calls++
		published = append(published, string(payload))
		if calls == 2 {
			return errors.New("boom")
		}
		return nil
	}
	sent, err := o.Relay(flaky)
	if err == nil || sent != 1 {
		t.Fatalf("Relay = (%d,%v) want (1, boom)", sent, err)
	}
	pend := o.Pending()
	if len(pend) != 2 || pend[0].ID != "e2" || pend[1].ID != "e3" {
		t.Fatalf("Pending after failure = %+v want [e2 e3] (stop, don't skip)", pend)
	}
	// Retry with a healthy publisher: remaining events delivered in order.
	good := func(topic string, payload []byte) error {
		published = append(published, string(payload))
		return nil
	}
	sent, err = o.Relay(good)
	if err != nil || sent != 2 {
		t.Fatalf("retry Relay = (%d,%v) want (2,nil)", sent, err)
	}
	if len(o.Pending()) != 0 || o.Len() != 3 {
		t.Errorf("after retry Pending=%d Len=%d want 0/3", len(o.Pending()), o.Len())
	}
	// e2 was attempted by the flaky relay (recorded, then error = ambiguous
	// ack loss) and republished on retry: at-least-once duplicate.
	if !reflect.DeepEqual(published, []string{"e1", "e2", "e2", "e3"}) {
		t.Errorf("published = %v want [e1 e2 e2 e3] (e2 duplicated)", published)
	}
}

func TestExecuteWithOutboxCommitAndAbort(t *testing.T) {
	// Commit: event added, relay delivers it.
	parts, _, _ := twoParts()
	c := NewCoordinator()
	o := NewOutbox()
	ev := OutboxEvent{ID: "ev1", Topic: "orders", Payload: []byte(`{"id":1}`)}
	if err := c.ExecuteWithOutbox("tx-ok", parts, ops("k", "v"), o, ev); err != nil {
		t.Fatalf("ExecuteWithOutbox: %v", err)
	}
	if o.Len() != 1 || len(o.Pending()) != 1 {
		t.Fatalf("outbox Len/Pending = %d/%d want 1/1", o.Len(), len(o.Pending()))
	}
	var delivered []string
	sent, err := o.Relay(func(topic string, payload []byte) error {
		delivered = append(delivered, topic+":"+string(payload))
		return nil
	})
	if err != nil || sent != 1 || !reflect.DeepEqual(delivered, []string{`orders:{"id":1}`}) {
		t.Fatalf("Relay = (%d,%v) delivered %v", sent, err, delivered)
	}

	// Abort: nothing added.
	parts2, a2, _ := twoParts()
	a2.SetFailPrepare(true)
	c2 := NewCoordinator()
	o2 := NewOutbox()
	err = c2.ExecuteWithOutbox("tx-abort", parts2, ops("k", "v"), o2, ev)
	if !errors.Is(err, ErrAborted) {
		t.Fatalf("abort ExecuteWithOutbox err = %v want ErrAborted", err)
	}
	if o2.Len() != 0 {
		t.Errorf("aborted tx added %d outbox events, want 0", o2.Len())
	}
}

func TestExecuteWithOutboxPreservesEventOnMidCommitFailure(t *testing.T) {
	parts, _, b := twoParts()
	b.FailNextCommit()
	c := NewCoordinator()
	o := NewOutbox()
	ev := OutboxEvent{ID: "ev-mid", Topic: "orders", Payload: []byte(`{"id":2}`)}
	err := c.ExecuteWithOutbox("tx-mid", parts, ops("k", "v"), o, ev)
	if err == nil || errors.Is(err, ErrAborted) {
		t.Fatalf("expected post-decision commit error, got %v", err)
	}
	// Commit decision is durable in the coordinator log, so outbox event must NOT be lost.
	if o.Len() != 1 || len(o.Pending()) != 1 {
		t.Fatalf("outbox Len/Pending = %d/%d, want 1/1 after commit decision", o.Len(), len(o.Pending()))
	}
	rep := Recover(c.LogCopy(), parts)
	if rep.Actions != 1 || b.Status("tx-mid") != StateCommitted {
		t.Fatalf("recovery failed to finish commit: rep=%+v status=%v", rep, b.Status("tx-mid"))
	}
}

func TestSagaSuccessOrder(t *testing.T) {
	var order []string
	step := func(name string) SagaStep {
		return SagaStep{
			Name:       name,
			Action:     func() error { order = append(order, "do:"+name); return nil },
			Compensate: func() error { order = append(order, "undo:"+name); return nil },
		}
	}
	if err := RunSaga([]SagaStep{step("a"), step("b"), step("c")}); err != nil {
		t.Fatalf("RunSaga: %v", err)
	}
	if !reflect.DeepEqual(order, []string{"do:a", "do:b", "do:c"}) {
		t.Errorf("order = %v want forward only", order)
	}
	if err := RunSaga(nil); err != nil {
		t.Errorf("RunSaga(nil) = %v want nil", err)
	}
}

func TestSagaFailureCompensatesReverseAndCollectsErrors(t *testing.T) {
	var order []string
	compErr := errors.New("compensation boom")
	stepErr := errors.New("step c failed")
	steps := []SagaStep{
		{Name: "a",
			Action:     func() error { order = append(order, "do:a"); return nil },
			Compensate: func() error { order = append(order, "undo:a"); return compErr }},
		{Name: "b",
			Action:     func() error { order = append(order, "do:b"); return nil },
			Compensate: func() error { order = append(order, "undo:b"); return nil }},
		{Name: "c",
			Action:     func() error { order = append(order, "do:c"); return stepErr },
			Compensate: func() error { order = append(order, "undo:c"); return nil }},
	}
	err := RunSaga(steps)
	if err == nil {
		t.Fatal("RunSaga: want SagaError")
	}
	if !errors.Is(err, stepErr) {
		t.Fatalf("errors.Is(err, stepErr) = false (SagaError should implement Unwrap)")
	}
	var se *SagaError
	if !errors.As(err, &se) {
		t.Fatalf("err type %T want *SagaError", err)
	}
	if se.FailedStep != "c" || se.Err == nil || !strings.Contains(se.Err.Error(), "step c failed") {
		t.Errorf("SagaError = %+v", se)
	}
	if len(se.CompensationErrors) != 1 || !errors.Is(se.CompensationErrors[0], compErr) {
		t.Errorf("CompensationErrors = %v want [compensation boom]", se.CompensationErrors)
	}
	// Reverse compensation of completed steps only: undo:b, undo:a (never undo:c).
	if !reflect.DeepEqual(order, []string{"do:a", "do:b", "do:c", "undo:b", "undo:a"}) {
		t.Errorf("order = %v", order)
	}
	if !strings.Contains(se.Error(), `"c"`) {
		t.Errorf("SagaError.Error() = %q", se.Error())
	}
}

func TestSagaFirstStepFailureCompensatesNothing(t *testing.T) {
	compensated := false
	steps := []SagaStep{
		{Name: "a",
			Action:     func() error { return errors.New("first fails") },
			Compensate: func() error { compensated = true; return nil }},
		{Name: "b",
			Action:     func() error { return nil },
			Compensate: func() error { compensated = true; return nil }},
	}
	err := RunSaga(steps)
	var se *SagaError
	if !errors.As(err, &se) || se.FailedStep != "a" {
		t.Fatalf("err = %v (%T) want SagaError FailedStep a", err, err)
	}
	if compensated {
		t.Error("compensation ran despite zero completed steps")
	}
	if len(se.CompensationErrors) != 0 {
		t.Errorf("CompensationErrors = %v want empty", se.CompensationErrors)
	}
}

func TestPrepareKeyLockPreventsConcurrentOverlap(t *testing.T) {
	p := NewMemParticipant()
	if !p.Prepare("tx1", ops("acct:1", "100")) {
		t.Fatal("tx1 Prepare failed")
	}
	// Concurrent tx2 touching locked key acct:1 must vote no.
	if p.Prepare("tx2", ops("acct:1", "200")) {
		t.Fatal("tx2 Prepare succeeded on key locked by prepared tx1")
	}
	if p.Status("tx2") != StateAborted {
		t.Fatalf("tx2 status = %v, want aborted", p.Status("tx2"))
	}
	// Disjoint key can still prepare concurrently.
	if !p.Prepare("tx3", ops("acct:2", "50")) {
		t.Fatal("tx3 Prepare on disjoint key failed")
	}
	if err := p.Commit("tx1"); err != nil {
		t.Fatalf("tx1 Commit: %v", err)
	}
	// Once tx1 commits (or rolls back), acct:1 lock is released for new tx4.
	if !p.Prepare("tx4", ops("acct:1", "300")) {
		t.Fatal("tx4 Prepare after tx1 Commit failed")
	}
}

func TestOutboxConcurrentRelayNoDuplicates(t *testing.T) {
	o := NewOutbox()
	for i := 0; i < 10; i++ {
		o.Add(OutboxEvent{ID: fmt.Sprintf("e-%d", i), Topic: "t", Payload: []byte("p")})
	}
	var mu sync.Mutex
	var delivered int
	var wg sync.WaitGroup
	for g := 0; g < 4; g++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			_, err := o.Relay(func(topic string, payload []byte) error {
				mu.Lock()
				delivered++
				mu.Unlock()
				return nil
			})
			if err != nil {
				t.Errorf("Relay: %v", err)
			}
		}()
	}
	wg.Wait()
	if delivered != 10 {
		t.Fatalf("concurrent Relay delivered %d events, want exactly 10", delivered)
	}
}

func TestOutboxDuplicateIDMarkSentAndRelay(t *testing.T) {
	o := NewOutbox()
	o.Add(OutboxEvent{ID: "dup", Topic: "t", Payload: []byte("1")})
	o.Add(OutboxEvent{ID: "dup", Topic: "t", Payload: []byte("2")})
	var payloads []string
	sent, err := o.Relay(func(topic string, payload []byte) error {
		payloads = append(payloads, string(payload))
		return nil
	})
	if err != nil || sent != 2 || len(payloads) != 2 {
		t.Fatalf("Relay = (%d,%v) payloads=%v, want (2,nil) with 2 deliveries", sent, err, payloads)
	}
	if len(o.Pending()) != 0 {
		t.Fatalf("Pending after Relay = %d, want 0", len(o.Pending()))
	}
}

func BenchmarkExecute2PC(b *testing.B) {
	parts, _, _ := twoParts()
	c := NewCoordinator()
	b.ReportAllocs()
	for i := 0; i < b.N; i++ {
		xid := fmt.Sprintf("bench-%d", i)
		if err := c.Execute(xid, parts, ops("k", "v")); err != nil {
			b.Fatal(err)
		}
	}
}

func BenchmarkOutboxRelay(b *testing.B) {
	b.ReportAllocs()
	for i := 0; i < b.N; i++ {
		o := NewOutbox()
		for j := 0; j < 10; j++ {
			o.Add(OutboxEvent{ID: fmt.Sprintf("e%d", j), Topic: "t", Payload: []byte("payload")})
		}
		sent, err := o.Relay(func(topic string, payload []byte) error { return nil })
		if err != nil || sent != 10 {
			b.Fatalf("Relay = (%d,%v)", sent, err)
		}
	}
}
