package resilience

import (
	"context"
	"errors"
	"math/rand"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

var errTemp = errors.New("temporary failure")
var errSentinel = errors.New("sentinel failure")

func TestPermanentError(t *testing.T) {
	if Permanent(nil) != nil {
		t.Fatal("Permanent(nil) must be nil")
	}
	err := Permanent(errSentinel)
	if !IsPermanent(err) {
		t.Fatal("Permanent(err) must satisfy IsPermanent")
	}
	if !errors.Is(err, errSentinel) {
		t.Fatalf("errors.Is must reach wrapped sentinel, got %v", err)
	}
	var pe *PermanentError
	if !errors.As(err, &pe) || pe.Err != errSentinel {
		t.Fatalf("errors.As must expose PermanentError.Err, got %v", pe)
	}
	// Wrapped permanent is still permanent, and double-wrapping is a no-op.
	if !IsPermanent(errors.Join(err, errTemp)) {
		t.Fatal("wrapped permanent error must be detected")
	}
	if Permanent(err) != err {
		t.Fatal("Permanent of an already-permanent error should return it unchanged")
	}
	if IsPermanent(errTemp) || IsPermanent(nil) {
		t.Fatal("temporary/nil errors must not be permanent")
	}
}

func TestBackoffBoundsAndCaps(t *testing.T) {
	b := Backoff{Base: 100 * time.Millisecond, Max: time.Second, Factor: 2}
	caps := []time.Duration{
		100 * time.Millisecond, 200 * time.Millisecond, 400 * time.Millisecond,
		800 * time.Millisecond, time.Second, time.Second, time.Second,
	}
	rnd := rand.New(rand.NewSource(1))
	for attempt, capD := range caps {
		for i := 0; i < 1000; i++ {
			d := b.Delay(attempt, rnd)
			if d < 0 || d > capD {
				t.Fatalf("attempt %d: delay %v outside [0,%v]", attempt, d, capD)
			}
		}
	}
	// Negative attempt is treated as 0.
	for i := 0; i < 100; i++ {
		if d := b.Delay(-3, rnd); d < 0 || d > 100*time.Millisecond {
			t.Fatalf("negative attempt delay %v exceeds attempt-0 cap", d)
		}
	}
}

func TestBackoffDefaultsAndNilRand(t *testing.T) {
	rnd := rand.New(rand.NewSource(1))
	// Zero Backoff: Base 100ms cap at attempt 0, Max 30s cap at large attempt.
	for i := 0; i < 1000; i++ {
		if d := (Backoff{}).Delay(0, rnd); d < 0 || d > 100*time.Millisecond {
			t.Fatalf("default attempt-0 delay %v exceeds 100ms", d)
		}
		if d := (Backoff{}).Delay(50, rnd); d < 0 || d > 30*time.Second {
			t.Fatalf("default large-attempt delay %v exceeds 30s", d)
		}
	}
	// Factor <= 1 defaults to 2: attempt 1 cap is 2*Base.
	b := Backoff{Base: time.Second, Max: time.Minute, Factor: 1}
	for i := 0; i < 1000; i++ {
		if d := b.Delay(1, rnd); d < 0 || d > 2*time.Second {
			t.Fatalf("default-factor attempt-1 delay %v exceeds 2s", d)
		}
	}
	// Nil Rand must not panic and stays within the cap.
	if d := b.Delay(0, nil); d < 0 || d > time.Second {
		t.Fatalf("nil-rand delay %v outside [0,1s]", d)
	}
}

func TestRetryBudgetWindowExpiry(t *testing.T) {
	t0 := time.Unix(1_700_000_000, 0)
	budget := NewRetryBudget(2, time.Minute)
	if !budget.Allow(t0) || !budget.Allow(t0.Add(time.Second)) {
		t.Fatal("first two retries within window must be allowed")
	}
	if budget.Allow(t0.Add(2 * time.Second)) {
		t.Fatal("third retry within window must be denied")
	}
	// 61s later both stamps have expired.
	if !budget.Allow(t0.Add(61 * time.Second)) {
		t.Fatal("retry after window expiry must be allowed")
	}
	if !budget.Allow(t0.Add(62 * time.Second)) {
		t.Fatal("second retry in fresh window must be allowed")
	}
	if budget.Allow(t0.Add(63 * time.Second)) {
		t.Fatal("budget must deny again once refilled")
	}
	if NewRetryBudget(0, time.Minute).Allow(t0) {
		t.Fatal("zero budget must deny every retry")
	}
}

// fakeClock is a manually advanced clock for breaker tests.
type fakeClock struct {
	mu  sync.Mutex
	now time.Time
}

func (c *fakeClock) Now() time.Time {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.now
}

func (c *fakeClock) Advance(d time.Duration) {
	c.mu.Lock()
	defer c.mu.Unlock()
	c.now = c.now.Add(d)
}

func newBreakerOnClock(clk *fakeClock, threshold int, window, cooldown time.Duration) *CircuitBreaker {
	cb := NewCircuitBreaker(threshold, window, cooldown)
	cb.NowFunc = clk.Now
	return cb
}

func TestCircuitStateString(t *testing.T) {
	if Closed.String() != "closed" || Open.String() != "open" || HalfOpen.String() != "half-open" {
		t.Fatalf("unexpected strings: %q %q %q", Closed, Open, HalfOpen)
	}
	if CircuitState(99).String() != "unknown" {
		t.Fatal("unknown state must stringify as \"unknown\"")
	}
}

func TestCircuitBreakerOpensAtThreshold(t *testing.T) {
	clk := &fakeClock{now: time.Unix(1_700_000_000, 0)}
	cb := newBreakerOnClock(clk, 3, time.Minute, 30*time.Second)
	if cb.State() != Closed || !cb.Allow() {
		t.Fatal("new breaker must be Closed and admitting")
	}
	cb.OnFailure()
	cb.OnFailure()
	if cb.State() != Closed {
		t.Fatal("breaker must stay Closed below threshold")
	}
	cb.OnFailure()
	if cb.State() != Open {
		t.Fatalf("breaker must open at threshold, got %v", cb.State())
	}
	if cb.Allow() {
		t.Fatal("open breaker must reject calls")
	}
}

func TestCircuitBreakerFailuresOutsideWindowPruned(t *testing.T) {
	clk := &fakeClock{now: time.Unix(1_700_000_000, 0)}
	cb := newBreakerOnClock(clk, 3, time.Minute, 30*time.Second)
	cb.OnFailure()
	clk.Advance(61 * time.Second) // first failure leaves the window
	cb.OnFailure()
	cb.OnFailure()
	if cb.State() != Closed {
		t.Fatal("failures outside the window must not count toward opening")
	}
	cb.OnFailure()
	if cb.State() != Open {
		t.Fatal("third failure inside the window must open the breaker")
	}
}

func TestCircuitBreakerSuccessInClosedDoesNotResetWindow(t *testing.T) {
	clk := &fakeClock{now: time.Unix(1_700_000_000, 0)}
	cb := newBreakerOnClock(clk, 3, time.Minute, 30*time.Second)
	cb.OnFailure()
	cb.OnFailure()
	cb.OnSuccess() // must NOT clear the sliding window
	cb.OnFailure()
	if cb.State() != Open {
		t.Fatal("success in Closed must not erase failures inside the window")
	}
}

func TestCircuitBreakerHalfOpenProbeSuccessCloses(t *testing.T) {
	clk := &fakeClock{now: time.Unix(1_700_000_000, 0)}
	cb := newBreakerOnClock(clk, 2, time.Minute, 30*time.Second)
	cb.OnFailure()
	cb.OnFailure()
	if cb.State() != Open {
		t.Fatal("breaker must be Open")
	}
	clk.Advance(29 * time.Second)
	if cb.State() != Open || cb.Allow() {
		t.Fatal("breaker must stay Open until the cooldown elapses")
	}
	clk.Advance(2 * time.Second) // 31s total: cooldown elapsed
	if cb.State() != HalfOpen {
		t.Fatalf("breaker must lazily become HalfOpen, got %v", cb.State())
	}
	if !cb.Allow() {
		t.Fatal("half-open breaker must admit its single probe")
	}
	if cb.Allow() {
		t.Fatal("half-open breaker must reject a second probe (probes=1)")
	}
	cb.OnSuccess()
	if cb.State() != Closed {
		t.Fatalf("probe success must close the breaker, got %v", cb.State())
	}
	// Failures were cleared: one new failure stays below threshold 2.
	cb.OnFailure()
	if cb.State() != Closed {
		t.Fatal("closing must clear the failure window")
	}
	if !cb.Allow() {
		t.Fatal("closed breaker must admit calls")
	}
}

func TestCircuitBreakerHalfOpenFailureReopens(t *testing.T) {
	clk := &fakeClock{now: time.Unix(1_700_000_000, 0)}
	cb := newBreakerOnClock(clk, 1, time.Minute, 30*time.Second)
	cb.OnFailure()
	clk.Advance(31 * time.Second)
	if !cb.Allow() {
		t.Fatal("half-open breaker must admit a probe after cooldown")
	}
	cb.OnFailure()
	if cb.State() != Open {
		t.Fatalf("half-open probe failure must reopen, got %v", cb.State())
	}
	if cb.Allow() {
		t.Fatal("reopened breaker must reject calls")
	}
	clk.Advance(29 * time.Second) // new cooldown not yet elapsed
	if cb.State() != Open {
		t.Fatal("reopened breaker must honor a fresh cooldown")
	}
	clk.Advance(2 * time.Second)
	if cb.State() != HalfOpen {
		t.Fatalf("breaker must become HalfOpen after fresh cooldown, got %v", cb.State())
	}
}

func TestIdempotencySequentialReplaySuccess(t *testing.T) {
	store := NewIdempotencyStore()
	var calls atomic.Int32
	fn := func() (any, error) {
		return int(calls.Add(1)), nil
	}
	v1, replayed1, err := store.Execute("k1", fn)
	if err != nil || replayed1 || v1 != 1 {
		t.Fatalf("first Execute: v=%v replayed=%v err=%v", v1, replayed1, err)
	}
	v2, replayed2, err := store.Execute("k1", fn)
	if err != nil || !replayed2 || v2 != 1 {
		t.Fatalf("replay Execute: v=%v replayed=%v err=%v (fn must not re-run)", v2, replayed2, err)
	}
	if calls.Load() != 1 {
		t.Fatalf("fn ran %d times, want exactly 1 per key", calls.Load())
	}
	if store.Len() != 1 {
		t.Fatalf("Len=%d, want 1", store.Len())
	}
	// A different key runs fn again.
	v3, replayed3, _ := store.Execute("k2", fn)
	if replayed3 || v3 != 2 || store.Len() != 2 {
		t.Fatalf("new key: v=%v replayed=%v Len=%d", v3, replayed3, store.Len())
	}
}

func TestIdempotencyErrorReplayed(t *testing.T) {
	store := NewIdempotencyStore()
	var calls atomic.Int32
	fn := func() (any, error) {
		calls.Add(1)
		return nil, errSentinel
	}
	v1, r1, err1 := store.Execute("boom", fn)
	v2, r2, err2 := store.Execute("boom", fn)
	if v1 != nil || v2 != nil || r1 || !r2 {
		t.Fatalf("error replay values/replayed: %v/%v %v/%v", v1, r1, v2, r2)
	}
	if !errors.Is(err1, errSentinel) || !errors.Is(err2, errSentinel) {
		t.Fatalf("both calls must surface the cached error: %v %v", err1, err2)
	}
	if calls.Load() != 1 {
		t.Fatalf("fn ran %d times, want exactly 1 even on error", calls.Load())
	}
}

func TestIdempotencyConcurrentSameKey(t *testing.T) {
	store := NewIdempotencyStore()
	var calls atomic.Int32
	entered := make(chan struct{})
	release := make(chan struct{})
	fn := func() (any, error) {
		if calls.Add(1) == 1 {
			close(entered)
		}
		<-release
		return "result", nil
	}
	const goroutines = 20
	var wg sync.WaitGroup
	results := make(chan struct {
		v        any
		replayed bool
		err      error
	}, goroutines)
	for i := 0; i < goroutines; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			v, replayed, err := store.Execute("hot-key", fn)
			results <- struct {
				v        any
				replayed bool
				err      error
			}{v, replayed, err}
		}()
	}
	select {
	case <-entered:
	case <-time.After(2 * time.Second):
		// fn never ran (e.g. an unimplemented Execute): fail fast instead
		// of hanging the whole suite on a blocked test.
		close(release)
		t.Fatal("fn was never invoked by any concurrent Execute caller")
	}
	// Give duplicates a moment to pile up waiting on done; even if some
	// arrive after release they must still replay, never re-run fn.
	time.Sleep(30 * time.Millisecond)
	close(release)
	wg.Wait()
	close(results)
	fresh := 0
	for r := range results {
		if r.err != nil || r.v != "result" {
			t.Fatalf("concurrent Execute: v=%v err=%v", r.v, r.err)
		}
		if !r.replayed {
			fresh++
		}
	}
	if fresh != 1 {
		t.Fatalf("exactly one caller must be fresh, got %d", fresh)
	}
	if calls.Load() != 1 {
		t.Fatalf("fn ran %d times under concurrency, want exactly 1", calls.Load())
	}
	if store.Len() != 1 {
		t.Fatalf("Len=%d, want 1", store.Len())
	}
}

func TestIdempotencyEmptyKeyBypassesStore(t *testing.T) {
	store := NewIdempotencyStore()
	var calls atomic.Int32
	fn := func() (any, error) { return int(calls.Add(1)), nil }
	v1, r1, err1 := store.Execute("", fn)
	v2, r2, err2 := store.Execute("", fn)
	if err1 != nil || err2 != nil || r1 || r2 || v1 != 1 || v2 != 2 {
		t.Fatalf("empty key must run fn every time: %v/%v %v/%v", v1, r1, v2, r2)
	}
	if store.Len() != 0 {
		t.Fatalf("empty key must cache nothing, Len=%d", store.Len())
	}
}

type sleepRecorder struct {
	mu   sync.Mutex
	durs []time.Duration
}

func (s *sleepRecorder) Sleep(d time.Duration) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.durs = append(s.durs, d)
}

func (s *sleepRecorder) durations() []time.Duration {
	s.mu.Lock()
	defer s.mu.Unlock()
	return append([]time.Duration(nil), s.durs...)
}

func testPolicy(sleeper *sleepRecorder) Policy {
	return Policy{
		MaxAttempts: 5,
		Backoff:     Backoff{Base: 100 * time.Millisecond, Max: time.Second, Factor: 2},
		Sleep:       sleeper.Sleep,
		Rand:        rand.New(rand.NewSource(1)),
	}
}

func TestCallWithPolicyFlakySucceedsOnThirdAttempt(t *testing.T) {
	sleeper := &sleepRecorder{}
	var calls atomic.Int32
	op := func(ctx context.Context) error {
		if calls.Add(1) < 3 {
			return errTemp
		}
		return nil
	}
	if err := CallWithPolicy(context.Background(), op, testPolicy(sleeper)); err != nil {
		t.Fatalf("flaky op must eventually succeed: %v", err)
	}
	if calls.Load() != 3 {
		t.Fatalf("op called %d times, want 3", calls.Load())
	}
	durs := sleeper.durations()
	if len(durs) != 2 {
		t.Fatalf("recorded %d sleeps, want 2 (one before each retry)", len(durs))
	}
	caps := []time.Duration{100 * time.Millisecond, 200 * time.Millisecond}
	for i, d := range durs {
		if d < 0 || d > caps[i] {
			t.Fatalf("sleep %d = %v exceeds full-jitter cap %v", i, d, caps[i])
		}
	}
}

func TestCallWithPolicyPermanentStopsImmediately(t *testing.T) {
	sleeper := &sleepRecorder{}
	var calls atomic.Int32
	op := func(ctx context.Context) error {
		calls.Add(1)
		return Permanent(errSentinel)
	}
	err := CallWithPolicy(context.Background(), op, testPolicy(sleeper))
	if !errors.Is(err, errSentinel) || !IsPermanent(err) {
		t.Fatalf("must return the permanent error, got %v", err)
	}
	if calls.Load() != 1 {
		t.Fatalf("permanent error must not retry: op called %d times", calls.Load())
	}
	if len(sleeper.durations()) != 0 {
		t.Fatal("permanent error must not sleep")
	}
}

func TestCallWithPolicyDefaultAttemptsIsThree(t *testing.T) {
	sleeper := &sleepRecorder{}
	var calls atomic.Int32
	op := func(ctx context.Context) error {
		calls.Add(1)
		return errTemp
	}
	p := testPolicy(sleeper)
	p.MaxAttempts = 0 // <= 0 means 3 total attempts
	err := CallWithPolicy(context.Background(), op, p)
	if !errors.Is(err, errTemp) {
		t.Fatalf("must return last temporary error, got %v", err)
	}
	if calls.Load() != 3 {
		t.Fatalf("default MaxAttempts: op called %d times, want 3 total", calls.Load())
	}
	if len(sleeper.durations()) != 2 {
		t.Fatalf("recorded %d sleeps, want 2", len(sleeper.durations()))
	}
}

func TestCallWithPolicyRetryBudgetExhausted(t *testing.T) {
	sleeper := &sleepRecorder{}
	var calls atomic.Int32
	op := func(ctx context.Context) error {
		calls.Add(1)
		return errTemp
	}
	p := testPolicy(sleeper)
	p.Budget = NewRetryBudget(1, time.Minute) // one retry per window
	err := CallWithPolicy(context.Background(), op, p)
	if !errors.Is(err, errTemp) {
		t.Fatalf("budget exhaustion must return the last error, got %v", err)
	}
	// Attempt 1 (free) fails -> budget allows retry 1 -> attempt 2 fails
	// -> budget denies -> stop. Two op calls, one sleep.
	if calls.Load() != 2 {
		t.Fatalf("op called %d times, want 2 with a 1-retry budget", calls.Load())
	}
	if len(sleeper.durations()) != 1 {
		t.Fatalf("recorded %d sleeps, want 1", len(sleeper.durations()))
	}
}

func TestCallWithPolicyBreakerOpenRejectsWithoutCallingOp(t *testing.T) {
	sleeper := &sleepRecorder{}
	br := NewCircuitBreaker(1, time.Minute, time.Minute)
	br.OnFailure() // threshold 1 -> Open (real clock, 1m cooldown)
	p := testPolicy(sleeper)
	p.Breaker = br
	var calls atomic.Int32
	op := func(ctx context.Context) error {
		calls.Add(1)
		return nil
	}
	err := CallWithPolicy(context.Background(), op, p)
	if !errors.Is(err, ErrCircuitOpen) {
		t.Fatalf("open breaker must return ErrCircuitOpen, got %v", err)
	}
	if calls.Load() != 0 {
		t.Fatalf("op must not run when the breaker is open, ran %d times", calls.Load())
	}
}

func TestCallWithPolicyHalfOpenProbeSuccessClosesBreaker(t *testing.T) {
	sleeper := &sleepRecorder{}
	clk := &fakeClock{now: time.Unix(1_700_000_000, 0)}
	br := newBreakerOnClock(clk, 1, time.Minute, 30*time.Second)
	br.OnFailure() // Open
	p := testPolicy(sleeper)
	p.Breaker = br
	// Still cooling down: rejected without calling op.
	var calls atomic.Int32
	op := func(ctx context.Context) error {
		calls.Add(1)
		return nil
	}
	if err := CallWithPolicy(context.Background(), op, p); !errors.Is(err, ErrCircuitOpen) {
		t.Fatalf("before cooldown: want ErrCircuitOpen, got %v", err)
	}
	clk.Advance(31 * time.Second)
	if err := CallWithPolicy(context.Background(), op, p); err != nil {
		t.Fatalf("half-open probe must run and succeed: %v", err)
	}
	if calls.Load() != 1 {
		t.Fatalf("probe op called %d times, want 1", calls.Load())
	}
	if br.State() != Closed {
		t.Fatalf("successful probe must close breaker, got %v", br.State())
	}
}

func TestCallWithPolicyBreakerSeesOneOutcomePerCall(t *testing.T) {
	sleeper := &sleepRecorder{}
	// Threshold 1: if each retry recorded a failure the breaker would open
	// mid-call; recording once per logical call keeps it Closed on success.
	br := NewCircuitBreaker(1, time.Minute, time.Minute)
	p := testPolicy(sleeper)
	p.Breaker = br
	var calls atomic.Int32
	flaky := func(ctx context.Context) error {
		if calls.Add(1) < 3 {
			return errTemp
		}
		return nil
	}
	if err := CallWithPolicy(context.Background(), flaky, p); err != nil {
		t.Fatalf("flaky call: %v", err)
	}
	if br.State() != Closed {
		t.Fatalf("successful logical call must leave breaker Closed, got %v", br.State())
	}
	// A fully failing logical call records exactly one failure -> opens.
	alwaysFail := func(ctx context.Context) error { return errTemp }
	p.MaxAttempts = 3
	if err := CallWithPolicy(context.Background(), alwaysFail, p); !errors.Is(err, errTemp) {
		t.Fatalf("failing call: %v", err)
	}
	if br.State() != Open {
		t.Fatalf("one failed logical call at threshold 1 must open breaker, got %v", br.State())
	}
}

func TestCallWithPolicyPermanentCountsTowardBreaker(t *testing.T) {
	sleeper := &sleepRecorder{}
	br := NewCircuitBreaker(1, time.Minute, time.Minute)
	p := testPolicy(sleeper)
	p.Breaker = br
	op := func(ctx context.Context) error { return Permanent(errSentinel) }
	if err := CallWithPolicy(context.Background(), op, p); !errors.Is(err, errSentinel) {
		t.Fatalf("want sentinel, got %v", err)
	}
	if br.State() != Open {
		t.Fatal("permanent failure must still record one breaker failure")
	}
}

func TestCallWithPolicyContextCancelledBeforeCall(t *testing.T) {
	sleeper := &sleepRecorder{}
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	var calls atomic.Int32
	op := func(ctx context.Context) error {
		calls.Add(1)
		return nil
	}
	err := CallWithPolicy(ctx, op, testPolicy(sleeper))
	if !errors.Is(err, context.Canceled) {
		t.Fatalf("cancelled context must return context.Canceled, got %v", err)
	}
	if calls.Load() != 0 {
		t.Fatalf("op must not run under a cancelled context, ran %d times", calls.Load())
	}
}

func BenchmarkBackoffDelay(b *testing.B) {
	backoff := Backoff{Base: 100 * time.Millisecond, Max: 30 * time.Second, Factor: 2}
	rnd := rand.New(rand.NewSource(1))
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		_ = backoff.Delay(i%8, rnd)
	}
}

func BenchmarkIdempotentReplay(b *testing.B) {
	store := NewIdempotencyStore()
	fn := func() (any, error) { return "value", nil }
	if _, _, err := store.Execute("bench-key", fn); err != nil {
		b.Fatal(err)
	}
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		v, replayed, err := store.Execute("bench-key", fn)
		if err != nil || !replayed || v != "value" {
			b.Fatalf("replay: v=%v replayed=%v err=%v", v, replayed, err)
		}
	}
}
