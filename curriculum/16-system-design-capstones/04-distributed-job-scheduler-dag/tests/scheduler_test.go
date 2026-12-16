package scheduler

import (
	"errors"
	"fmt"
	"runtime"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

func TestDAGCycleAndValidation(t *testing.T) {
	s := NewScheduler()

	// Self-loop rejected atomically.
	if err := s.SubmitDAG([]JobSpec{{ID: "self", DependsOn: []string{"self"}}}); !errors.Is(err, ErrCycleDetected) {
		t.Fatalf("expected ErrCycleDetected for self-loop, got %v", err)
	}
	if _, err := s.Status("self"); !errors.Is(err, ErrJobNotFound) {
		t.Fatalf("expected atomic rollback after cycle detection, got err=%v", err)
	}

	// 3-node cycle rejected atomically.
	err := s.SubmitDAG([]JobSpec{
		{ID: "A", DependsOn: []string{"C"}},
		{ID: "B", DependsOn: []string{"A"}},
		{ID: "C", DependsOn: []string{"B"}},
	})
	if !errors.Is(err, ErrCycleDetected) {
		t.Fatalf("expected ErrCycleDetected for 3-cycle, got %v", err)
	}
	if _, ok := s.Poll("w1", 100, 0); ok {
		t.Fatalf("expected no jobs scheduled after rejected DAG")
	}

	// Unknown dependency rejected atomically.
	if err := s.SubmitDAG([]JobSpec{{ID: "A", DependsOn: []string{"missing"}}}); !errors.Is(err, ErrUnknownDependency) {
		t.Fatalf("expected ErrUnknownDependency, got %v", err)
	}

	// Duplicate ID rejected.
	if err := s.SubmitDAG([]JobSpec{{ID: "X"}, {ID: "X"}}); !errors.Is(err, ErrDuplicateJob) {
		t.Fatalf("expected ErrDuplicateJob, got %v", err)
	}
}

func TestDiamondDAGExecutionOrder(t *testing.T) {
	s := NewScheduler()
	err := s.SubmitDAG([]JobSpec{
		{ID: "A"},
		{ID: "B", DependsOn: []string{"A"}},
		{ID: "C", DependsOn: []string{"A"}},
		{ID: "D", DependsOn: []string{"B", "C"}},
	})
	if err != nil {
		t.Fatalf("SubmitDAG failed: %v", err)
	}

	// Only A is ready initially.
	l1, ok := s.Poll("w1", 100, 0)
	if !ok || l1.JobID != "A" {
		t.Fatalf("expected A first, got (%+v, %v)", l1, ok)
	}
	if _, ok := s.Poll("w2", 100, 1); ok {
		t.Fatalf("expected no other jobs ready while A is running")
	}

	if err := s.Complete("A", "w1", l1.Token, 10); err != nil {
		t.Fatalf("Complete(A): %v", err)
	}

	// B and C become ready; deterministic alphabetical tie-breaking picks B then C.
	lb, ok := s.Poll("w1", 100, 11)
	if !ok || lb.JobID != "B" {
		t.Fatalf("expected B next, got (%+v, %v)", lb, ok)
	}
	lc, ok := s.Poll("w2", 100, 11)
	if !ok || lc.JobID != "C" {
		t.Fatalf("expected C next, got (%+v, %v)", lc, ok)
	}

	// Complete B only -> D still pending until C completes.
	if err := s.Complete("B", "w1", lb.Token, 20); err != nil {
		t.Fatalf("Complete(B): %v", err)
	}
	if snap, _ := s.Status("D"); snap.State != StatePending {
		t.Fatalf("expected D still pending before C finishes, got %s", snap.State)
	}

	if err := s.Complete("C", "w2", lc.Token, 30); err != nil {
		t.Fatalf("Complete(C): %v", err)
	}
	ld, ok := s.Poll("w1", 100, 31)
	if !ok || ld.JobID != "D" {
		t.Fatalf("expected D ready after B and C succeeded, got (%+v, %v)", ld, ok)
	}
	if err := s.Complete("D", "w1", ld.Token, 40); err != nil {
		t.Fatalf("Complete(D): %v", err)
	}
	if snap, _ := s.Status("D"); snap.State != StateSucceeded {
		t.Fatalf("expected D succeeded, got %s", snap.State)
	}
}

func TestLeaseExpiryAndZombieWorkerFencing(t *testing.T) {
	s := NewScheduler()
	sink := NewFencedSink()
	if err := s.SubmitDAG([]JobSpec{{ID: "job1", MaxRetries: 2, BackoffMs: 10}}); err != nil {
		t.Fatalf("SubmitDAG: %v", err)
	}

	// Worker 1 acquires lease with token 1 (expires at t=100).
	l1, ok := s.Poll("w1", 100, 0)
	if !ok || l1.Token == 0 {
		t.Fatalf("Poll w1 failed: (%+v, %v)", l1, ok)
	}

	// Worker 1 stalls past expiry (t=100) and backoff (ready again at 100+10=110).
	// Worker 2 polls at t=150 -> reaps expired w1 lease and receives higher monotonic token.
	l2, ok := s.Poll("w2", 100, 150)
	if !ok || l2.JobID != "job1" || l2.Token <= l1.Token {
		t.Fatalf("expected w2 to get job1 with higher token (> %d), got (%+v, %v)", l1.Token, l2, ok)
	}

	// Worker 2 writes to FencedSink and completes.
	if err := sink.Write("result", "from-w2", l2.Token); err != nil {
		t.Fatalf("w2 sink write failed: %v", err)
	}

	// Zombie worker 1 wakes up and tries to heartbeat, write to sink, and complete with stale token 1.
	if err := s.Heartbeat("job1", "w1", l1.Token, 100, 160); !errors.Is(err, ErrStaleFenceToken) {
		t.Fatalf("expected ErrStaleFenceToken on zombie Heartbeat, got %v", err)
	}
	if err := sink.Write("result", "zombie-w1", l1.Token); !errors.Is(err, ErrStaleFenceToken) {
		t.Fatalf("expected ErrStaleFenceToken on zombie FencedSink.Write, got %v", err)
	}
	if err := s.Complete("job1", "w1", l1.Token, 165); !errors.Is(err, ErrStaleFenceToken) {
		t.Fatalf("expected ErrStaleFenceToken on zombie Complete, got %v", err)
	}

	if err := s.Complete("job1", "w2", l2.Token, 170); err != nil {
		t.Fatalf("w2 Complete failed: %v", err)
	}
	if val, tok, ok := sink.Read("result"); !ok || val != "from-w2" || tok != l2.Token {
		t.Fatalf("sink corrupted by zombie: (%q, %d, %v)", val, tok, ok)
	}
}

func TestHeartbeatKeepsLeaseAlive(t *testing.T) {
	s := NewScheduler()
	if err := s.SubmitDAG([]JobSpec{{ID: "long-job"}}); err != nil {
		t.Fatalf("SubmitDAG: %v", err)
	}

	l, ok := s.Poll("w1", 100, 0)
	if !ok {
		t.Fatalf("Poll failed")
	}
	if err := s.Heartbeat("long-job", "w1", l.Token, 100, 80); err != nil {
		t.Fatalf("Heartbeat failed: %v", err)
	}
	if reaped := s.ReapExpired(120); reaped != 0 {
		t.Fatalf("expected 0 reaped jobs after heartbeat extended expiry to 180, got %d", reaped)
	}
	if err := s.Complete("long-job", "w1", l.Token, 150); err != nil {
		t.Fatalf("Complete after heartbeat failed: %v", err)
	}
}

func TestExponentialBackoffAndDLQ(t *testing.T) {
	s := NewScheduler()
	if err := s.SubmitDAG([]JobSpec{
		{ID: "flaky", MaxRetries: 2, BackoffMs: 100},
		{ID: "downstream", DependsOn: []string{"flaky"}},
	}); err != nil {
		t.Fatalf("SubmitDAG: %v", err)
	}

	// Attempt 1 fails at t=0 -> backoff 100ms -> ready at t=100.
	l1, ok := s.Poll("w1", 50, 0)
	if !ok {
		t.Fatalf("expected attempt 1 poll")
	}
	if err := s.Fail("flaky", "w1", l1.Token, "transient error 1", 0); err != nil {
		t.Fatalf("Fail 1: %v", err)
	}
	if _, ok := s.Poll("w1", 50, 99); ok {
		t.Fatalf("job polled before 100ms backoff elapsed")
	}

	// Attempt 2 fails at t=100 -> backoff 200ms -> ready at t=300.
	l2, ok := s.Poll("w1", 50, 100)
	if !ok || l2.Attempt != 2 {
		t.Fatalf("expected attempt 2 at t=100, got (%+v, %v)", l2, ok)
	}
	if err := s.Fail("flaky", "w1", l2.Token, "transient error 2", 100); err != nil {
		t.Fatalf("Fail 2: %v", err)
	}
	if _, ok := s.Poll("w1", 50, 299); ok {
		t.Fatalf("job polled before 200ms exponential backoff elapsed")
	}

	// Attempt 3 fails at t=300 -> exhausted MaxRetries (2) -> DLQ.
	l3, ok := s.Poll("w1", 50, 300)
	if !ok || l3.Attempt != 3 {
		t.Fatalf("expected attempt 3 at t=300, got (%+v, %v)", l3, ok)
	}
	if err := s.Fail("flaky", "w1", l3.Token, "permanent error", 300); err != nil {
		t.Fatalf("Fail 3: %v", err)
	}

	dlq := s.DLQ()
	if len(dlq) != 1 || dlq[0] != "flaky" {
		t.Fatalf("expected DLQ=[flaky], got %v", dlq)
	}
	if snap, _ := s.Status("downstream"); snap.State != StatePending {
		t.Fatalf("expected downstream to stay pending while flaky is in DLQ, got %s", snap.State)
	}
}

func TestDLQReplayUnblocksDownstream(t *testing.T) {
	s := NewScheduler()
	_ = s.SubmitDAG([]JobSpec{
		{ID: "parent", MaxRetries: 0},
		{ID: "child", DependsOn: []string{"parent"}},
	})

	l1, _ := s.Poll("w1", 50, 0)
	_ = s.Fail("parent", "w1", l1.Token, "bad input", 10)
	if dlq := s.DLQ(); len(dlq) != 1 || dlq[0] != "parent" {
		t.Fatalf("expected parent in DLQ, got %v", dlq)
	}

	if err := s.ReplayDLQ("parent", 20); err != nil {
		t.Fatalf("ReplayDLQ failed: %v", err)
	}
	if dlq := s.DLQ(); len(dlq) != 0 {
		t.Fatalf("expected empty DLQ after replay, got %v", dlq)
	}

	l2, ok := s.Poll("w2", 50, 20)
	if !ok || l2.JobID != "parent" || l2.Attempt != 1 {
		t.Fatalf("expected replayed parent with reset Attempts=1, got (%+v, %v)", l2, ok)
	}
	if err := s.Complete("parent", "w2", l2.Token, 30); err != nil {
		t.Fatalf("Complete(parent): %v", err)
	}

	lc, ok := s.Poll("w2", 50, 31)
	if !ok || lc.JobID != "child" {
		t.Fatalf("expected child unblocked after replayed parent succeeded, got (%+v, %v)", lc, ok)
	}
}

func TestLeaseExpiryCountsTowardMaxRetries(t *testing.T) {
	s := NewScheduler()
	_ = s.SubmitDAG([]JobSpec{{ID: "poison", MaxRetries: 1, BackoffMs: 0}})

	// Attempt 1 crashes (lease expires).
	if _, ok := s.Poll("w1", 50, 0); !ok {
		t.Fatalf("poll 1 failed")
	}
	if n := s.ReapExpired(50); n != 1 {
		t.Fatalf("expected 1 reaped job, got %d", n)
	}

	// Attempt 2 crashes (lease expires) -> exceeds MaxRetries=1 -> DLQ.
	if _, ok := s.Poll("w2", 50, 60); !ok {
		t.Fatalf("poll 2 failed")
	}
	if n := s.ReapExpired(110); n != 1 {
		t.Fatalf("expected 1 reaped job on second crash, got %d", n)
	}
	if dlq := s.DLQ(); len(dlq) != 1 || dlq[0] != "poison" {
		t.Fatalf("expected poison-pill job in DLQ after repeated crashes, got %v", dlq)
	}
}

func TestLeaseErrorsFabricatedTokensAndTTLGuards(t *testing.T) {
	s := NewScheduler()
	if err := s.SubmitDAG([]JobSpec{{ID: "j1", MaxRetries: 1, BackoffMs: 25}}); err != nil {
		t.Fatalf("SubmitDAG: %v", err)
	}

	// Unknown job errors.
	if _, err := s.Status("missing"); !errors.Is(err, ErrJobNotFound) {
		t.Fatalf("expected ErrJobNotFound on Status, got %v", err)
	}
	if err := s.Complete("missing", "w1", 1, 0); !errors.Is(err, ErrJobNotFound) {
		t.Fatalf("expected ErrJobNotFound on Complete, got %v", err)
	}
	if err := s.ReplayDLQ("missing", 0); !errors.Is(err, ErrJobNotFound) {
		t.Fatalf("expected ErrJobNotFound on ReplayDLQ, got %v", err)
	}
	if err := s.ReplayDLQ("j1", 0); !errors.Is(err, ErrNotInDLQ) {
		t.Fatalf("expected ErrNotInDLQ for ready job, got %v", err)
	}

	// Poll rejects non-positive leaseTTLMs.
	if _, ok := s.Poll("w1", 0, 0); ok {
		t.Fatal("expected Poll with leaseTTLMs=0 to return false")
	}
	if _, ok := s.Poll("w1", -10, 0); ok {
		t.Fatal("expected Poll with negative leaseTTLMs to return false")
	}

	l, ok := s.Poll("w1", 50, 10)
	if !ok {
		t.Fatal("expected Poll to succeed")
	}

	// Heartbeat rejects non-positive leaseTTLMs.
	if err := s.Heartbeat("j1", "w1", l.Token, 0, 20); !errors.Is(err, ErrInvalidState) {
		t.Fatalf("expected ErrInvalidState for Heartbeat with leaseTTLMs=0, got %v", err)
	}

	// Fabricated future token or zero token rejected as ErrInvalidState (not ErrStaleFenceToken).
	if err := s.Complete("j1", "w1", l.Token+99, 20); !errors.Is(err, ErrInvalidState) {
		t.Fatalf("expected ErrInvalidState for fabricated future token, got %v", err)
	}
	if err := s.Heartbeat("j1", "w1", 0, 50, 20); !errors.Is(err, ErrInvalidState) {
		t.Fatalf("expected ErrInvalidState for zero token, got %v", err)
	}

	// Wrong worker rejected with ErrWrongWorker.
	if err := s.Heartbeat("j1", "w2", l.Token, 50, 20); !errors.Is(err, ErrWrongWorker) {
		t.Fatalf("expected ErrWrongWorker on Heartbeat, got %v", err)
	}
	if err := s.Complete("j1", "w2", l.Token, 20); !errors.Is(err, ErrWrongWorker) {
		t.Fatalf("expected ErrWrongWorker on Complete, got %v", err)
	}
	if err := s.Fail("j1", "w2", l.Token, "nope", 20); !errors.Is(err, ErrWrongWorker) {
		t.Fatalf("expected ErrWrongWorker on Fail, got %v", err)
	}

	// Expired lease rejected with ErrLeaseExpired.
	if err := s.Complete("j1", "w1", l.Token, 60); !errors.Is(err, ErrLeaseExpired) {
		t.Fatalf("expected ErrLeaseExpired on Complete at expiry, got %v", err)
	}
	if err := s.Heartbeat("j1", "w1", l.Token, 50, 65); !errors.Is(err, ErrLeaseExpired) {
		t.Fatalf("expected ErrLeaseExpired on Heartbeat after expiry, got %v", err)
	}

	// Lazy reap during Poll at t=70 computes backoff from ExpiresAtMs (60 + 25 = 85), not 70 + 25 = 95.
	if _, ok := s.Poll("w2", 50, 70); ok {
		t.Fatal("expected job to remain in backoff until 85ms")
	}
	l2, ok := s.Poll("w2", 50, 85)
	if !ok || l2.Token <= l.Token {
		t.Fatalf("expected job ready at ExpiresAtMs+BackoffMs (85ms), got (%+v, %v)", l2, ok)
	}
}

func TestIncrementalSubmitDAGAndDuplicateDependsOn(t *testing.T) {
	s := NewScheduler()
	if err := s.SubmitDAG([]JobSpec{
		{ID: "base-done"},
		{ID: "base-active"},
	}); err != nil {
		t.Fatalf("SubmitDAG 1: %v", err)
	}

	// Complete base-done so a subsequent DAG depending on it starts Ready immediately.
	l1, _ := s.Poll("w1", 100, 0) // base-active
	l2, _ := s.Poll("w1", 100, 0) // base-done
	if l2.JobID != "base-done" {
		t.Fatalf("expected base-done second, got %s", l2.JobID)
	}
	if err := s.Complete("base-done", "w1", l2.Token, 5); err != nil {
		t.Fatalf("Complete base-done: %v", err)
	}

	// Incremental DAG referencing both an already-succeeded prior job and an active prior job,
	// plus duplicate DependsOn entries.
	err := s.SubmitDAG([]JobSpec{
		{ID: "ready-inc", DependsOn: []string{"base-done", "base-done"}},
		{ID: "pending-inc", DependsOn: []string{"base-active", "base-active", "ready-inc"}},
	})
	if err != nil {
		t.Fatalf("SubmitDAG 2: %v", err)
	}

	if snap, err := s.Status("ready-inc"); err != nil || snap.State != StateReady {
		t.Fatalf("expected ready-inc to start StateReady, got (%+v, %v)", snap, err)
	}
	if snap, err := s.Status("pending-inc"); err != nil || snap.State != StatePending {
		t.Fatalf("expected pending-inc to start StatePending, got (%+v, %v)", snap, err)
	}

	// Complete base-active and ready-inc -> pending-inc becomes ready.
	if err := s.Complete("base-active", "w1", l1.Token, 10); err != nil {
		t.Fatalf("Complete base-active: %v", err)
	}
	lr, ok := s.Poll("w1", 100, 11)
	if !ok || lr.JobID != "ready-inc" {
		t.Fatalf("expected ready-inc polled, got (%+v, %v)", lr, ok)
	}
	if err := s.Complete("ready-inc", "w1", lr.Token, 12); err != nil {
		t.Fatalf("Complete ready-inc: %v", err)
	}
	lp, ok := s.Poll("w1", 100, 13)
	if !ok || lp.JobID != "pending-inc" {
		t.Fatalf("expected pending-inc ready after dependencies succeeded, got (%+v, %v)", lp, ok)
	}
}

func TestConcurrentWorkersWithRace(t *testing.T) {
	s := NewScheduler()
	sink := NewFencedSink()
	var specs []JobSpec
	for i := 0; i < 20; i++ {
		id := fmt.Sprintf("job-%02d", i)
		var deps []string
		if i >= 5 {
			deps = []string{fmt.Sprintf("job-%02d", i-5)}
		}
		specs = append(specs, JobSpec{ID: id, DependsOn: deps, MaxRetries: 2, BackoffMs: 0})
	}
	if err := s.SubmitDAG(specs); err != nil {
		t.Fatalf("SubmitDAG: %v", err)
	}

	var completed atomic.Int32
	var clock atomic.Int64
	var wg sync.WaitGroup
	errCh := make(chan error, 16)
	start := time.Now()

	for w := 0; w < 4; w++ {
		workerID := fmt.Sprintf("w-%d", w)
		wg.Add(1)
		go func(wid string) {
			defer wg.Done()
			for completed.Load() < 20 && time.Since(start) < 300*time.Millisecond {
				now := clock.Add(1)
				lease, ok := s.Poll(wid, 50, now)
				if !ok {
					runtime.Gosched()
					continue
				}
				_ = s.Heartbeat(lease.JobID, wid, lease.Token, 50, now+1)
				if err := sink.Write(lease.JobID, wid, lease.Token); err != nil {
					errCh <- err
					return
				}
				if err := s.Complete(lease.JobID, wid, lease.Token, now+2); err != nil {
					errCh <- err
					return
				}
				completed.Add(1)
			}
		}(workerID)
	}

	wg.Wait()
	close(errCh)
	for err := range errCh {
		t.Fatalf("concurrent worker error: %v", err)
	}
	if got := completed.Load(); got != 20 {
		t.Fatalf("expected all 20 jobs completed, got %d", got)
	}
	for i := 0; i < 20; i++ {
		id := fmt.Sprintf("job-%02d", i)
		snap, err := s.Status(id)
		if err != nil || snap.State != StateSucceeded {
			t.Fatalf("expected %s succeeded, got (%+v, %v)", id, snap, err)
		}
		if _, _, ok := sink.Read(id); !ok {
			t.Fatalf("expected sink entry for %s", id)
		}
	}
}
