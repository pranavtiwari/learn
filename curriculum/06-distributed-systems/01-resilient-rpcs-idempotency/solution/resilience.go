package resilience

import (
	"context"
	"errors"
	"math"
	"math/rand"
	"sync"
	"time"
)

// ErrNotImplemented is returned by unimplemented starter methods.
var ErrNotImplemented = errors.New("TODO: not implemented")

// ErrCircuitOpen is returned by CallWithPolicy when the circuit breaker
// refuses admission (state Open, or HalfOpen with all probes in flight).
var ErrCircuitOpen = errors.New("circuit breaker is open")

// PermanentError marks an error as permanent: retrying the same operation
// will not help (e.g. validation failure, permission denied). CallWithPolicy
// returns it immediately without retrying.
type PermanentError struct {
	Err error
}

// Error returns the wrapped error's message.
func (e *PermanentError) Error() string {
	if e == nil || e.Err == nil {
		return "permanent error"
	}
	return e.Err.Error()
}

// Unwrap returns the wrapped error so errors.Is/errors.As reach it.
func (e *PermanentError) Unwrap() error {
	if e == nil {
		return nil
	}
	return e.Err
}

// Permanent wraps err as a permanent error. Permanent(nil) returns nil;
// wrapping an already-permanent error returns it unchanged.
func Permanent(err error) error {
	if err == nil {
		return nil
	}
	var pe *PermanentError
	if errors.As(err, &pe) {
		return err
	}
	return &PermanentError{Err: err}
}

// IsPermanent reports whether err is (or wraps) a PermanentError.
func IsPermanent(err error) bool {
	var pe *PermanentError
	return errors.As(err, &pe)
}

// Backoff configures full-jitter exponential backoff.
//
// Delay defaults: Base <= 0 means 100ms, Max <= 0 means 30s, Factor <= 1
// means 2. attempt is 0-based: the cap is min(Max, Base*Factor^attempt).
type Backoff struct {
	Base   time.Duration
	Max    time.Duration
	Factor float64
}

// Delay returns a full-jitter delay in [0, cap] where
// cap = min(Max, Base*Factor^attempt), drawn uniformly via rnd. A negative
// attempt is treated as 0. A nil rnd deterministically returns cap/2
// instead of panicking (callers that need randomness pass a seeded Rand).
func (b Backoff) Delay(attempt int, rnd *rand.Rand) time.Duration {
	base := b.Base
	if base <= 0 {
		base = 100 * time.Millisecond
	}
	maxD := b.Max
	if maxD <= 0 {
		maxD = 30 * time.Second
	}
	factor := b.Factor
	if factor <= 1 {
		factor = 2
	}
	if attempt < 0 {
		attempt = 0
	}
	// Compute in float64 and clamp before converting, so a huge attempt
	// (or Factor) cannot overflow time.Duration.
	scaled := float64(base) * math.Pow(factor, float64(attempt))
	capD := maxD
	if scaled < float64(maxD) {
		capD = time.Duration(scaled)
	}
	if capD <= 0 {
		capD = base
	}
	if rnd == nil {
		return capD / 2
	}
	// Full jitter: uniform in [0, cap], inclusive of both ends.
	return time.Duration(rnd.Int63n(int64(capD) + 1))
}

// RetryBudget bounds how many retries (not first attempts) may be taken
// inside a sliding window, so a struggling dependency cannot be hammered
// by unbounded client retries.
type RetryBudget struct {
	mu         sync.Mutex
	stamps     []time.Time
	maxRetries int
	window     time.Duration
}

// NewRetryBudget creates a budget allowing at most maxRetries retries per
// window. maxRetries < 0 is treated as 0; window <= 0 means time.Minute.
func NewRetryBudget(maxRetries int, window time.Duration) *RetryBudget {
	if maxRetries < 0 {
		maxRetries = 0
	}
	if window <= 0 {
		window = time.Minute
	}
	return &RetryBudget{maxRetries: maxRetries, window: window}
}

// Allow records a retry at now and returns true if the budget (after
// purging stamps at or before now-window) still has room. The first
// attempt of a logical call is free — callers only consult Allow before
// a retry, never before the first try.
func (b *RetryBudget) Allow(now time.Time) bool {
	b.mu.Lock()
	defer b.mu.Unlock()
	cutoff := now.Add(-b.window)
	kept := b.stamps[:0]
	for _, t := range b.stamps {
		if t.After(cutoff) {
			kept = append(kept, t)
		}
	}
	b.stamps = kept
	if len(b.stamps) < b.maxRetries {
		b.stamps = append(b.stamps, now)
		return true
	}
	return false
}

// CircuitState is the circuit breaker's state.
type CircuitState int

const (
	Closed CircuitState = iota
	Open
	HalfOpen
)

// String returns "closed", "open", "half-open", or "unknown".
func (s CircuitState) String() string {
	switch s {
	case Closed:
		return "closed"
	case Open:
		return "open"
	case HalfOpen:
		return "half-open"
	default:
		return "unknown"
	}
}

// CircuitBreaker fails fast while a dependency is failing: after
// FailureThreshold failures inside Window it opens for Cooldown, then
// admits a limited number of HalfOpen probe(s). One probe success closes
// it; a probe failure reopens it. Successes while Closed do NOT clear the
// sliding failure window (only time passing prunes failures).
type CircuitBreaker struct {
	FailureThreshold int
	Window           time.Duration
	HalfOpenProbes   int
	Cooldown         time.Duration
	// NowFunc supplies the current time; nil means time.Now. Tests inject
	// a fake clock here.
	NowFunc func() time.Time

	mu               sync.Mutex
	state            CircuitState
	failures         []time.Time
	openedAt         time.Time
	halfOpenInFlight int
}

// NewCircuitBreaker creates a Closed breaker. threshold < 1 means 5,
// window <= 0 means time.Minute, cooldown <= 0 means 30s, and
// HalfOpenProbes defaults to 1.
func NewCircuitBreaker(threshold int, window, cooldown time.Duration) *CircuitBreaker {
	if threshold < 1 {
		threshold = 5
	}
	if window <= 0 {
		window = time.Minute
	}
	if cooldown <= 0 {
		cooldown = 30 * time.Second
	}
	return &CircuitBreaker{
		FailureThreshold: threshold,
		Window:           window,
		HalfOpenProbes:   1,
		Cooldown:         cooldown,
		NowFunc:          time.Now,
		state:            Closed,
	}
}

func (cb *CircuitBreaker) now() time.Time {
	if cb.NowFunc != nil {
		return cb.NowFunc()
	}
	return time.Now()
}

func (cb *CircuitBreaker) threshold() int {
	if cb.FailureThreshold < 1 {
		return 5
	}
	return cb.FailureThreshold
}

func (cb *CircuitBreaker) window() time.Duration {
	if cb.Window <= 0 {
		return time.Minute
	}
	return cb.Window
}

func (cb *CircuitBreaker) cooldown() time.Duration {
	if cb.Cooldown <= 0 {
		return 30 * time.Second
	}
	return cb.Cooldown
}

func (cb *CircuitBreaker) probes() int {
	if cb.HalfOpenProbes < 1 {
		return 1
	}
	return cb.HalfOpenProbes
}

// transitionLocked applies the lazy Open -> HalfOpen transition once the
// cooldown has elapsed. Caller must hold cb.mu.
func (cb *CircuitBreaker) transitionLocked(now time.Time) {
	if cb.state == Open && !now.Before(cb.openedAt.Add(cb.cooldown())) {
		cb.state = HalfOpen
		cb.halfOpenInFlight = 0
	}
}

func (cb *CircuitBreaker) pruneLocked(now time.Time) {
	cutoff := now.Add(-cb.window())
	kept := cb.failures[:0]
	for _, t := range cb.failures {
		if t.After(cutoff) {
			kept = append(kept, t)
		}
	}
	cb.failures = kept
}

// State returns the current state, lazily transitioning Open -> HalfOpen
// once the cooldown has elapsed.
func (cb *CircuitBreaker) State() CircuitState {
	cb.mu.Lock()
	defer cb.mu.Unlock()
	cb.transitionLocked(cb.now())
	return cb.state
}

// Allow reports whether a call may proceed. Closed always allows. Open
// rejects until the cooldown elapses (then it becomes HalfOpen). HalfOpen
// allows while fewer than HalfOpenProbes probes are in flight; admitting
// a probe counts as in flight until OnSuccess/OnFailure.
func (cb *CircuitBreaker) Allow() bool {
	cb.mu.Lock()
	defer cb.mu.Unlock()
	cb.transitionLocked(cb.now())
	switch cb.state {
	case Closed:
		return true
	case HalfOpen:
		if cb.halfOpenInFlight < cb.probes() {
			cb.halfOpenInFlight++
			return true
		}
		return false
	default: // Open
		return false
	}
}

// OnSuccess records a successful call. In HalfOpen a single success
// closes the breaker and clears failures and in-flight probes. In Closed
// it does not reset the sliding failure window.
func (cb *CircuitBreaker) OnSuccess() {
	cb.mu.Lock()
	defer cb.mu.Unlock()
	if cb.state == HalfOpen {
		cb.state = Closed
		cb.failures = nil
		cb.halfOpenInFlight = 0
	}
}

// OnFailure records a failed call. In HalfOpen it reopens the breaker
// immediately. In Closed it prunes failures older than Window, appends
// now, and opens the breaker once FailureThreshold failures fall inside
// the window. In Open it is ignored (no call should have been admitted).
func (cb *CircuitBreaker) OnFailure() {
	cb.mu.Lock()
	defer cb.mu.Unlock()
	now := cb.now()
	cb.transitionLocked(now)
	switch cb.state {
	case HalfOpen:
		cb.state = Open
		cb.openedAt = now
		cb.halfOpenInFlight = 0
	case Closed:
		cb.pruneLocked(now)
		cb.failures = append(cb.failures, now)
		if len(cb.failures) >= cb.threshold() {
			cb.state = Open
			cb.openedAt = now
			cb.halfOpenInFlight = 0
		}
	default: // Open: ignore
	}
}

type idemEntry struct {
	done  chan struct{}
	value any
	err   error
}

// IdempotencyStore deduplicates work by key: fn runs at most once per key
// ever, and later/concurrent callers replay the same value and error.
// Both successes and errors are cached (at-most-once side effects).
// The empty key bypasses the store entirely.
type IdempotencyStore struct {
	mu      sync.Mutex
	entries map[string]*idemEntry
}

// NewIdempotencyStore creates an empty store.
func NewIdempotencyStore() *IdempotencyStore {
	return &IdempotencyStore{entries: make(map[string]*idemEntry)}
}

// Execute runs fn exactly once per non-empty key. The first caller
// registers the entry, then runs fn WITHOUT holding the store mutex and
// returns replayed=false; concurrent or later callers wait on the entry's
// done channel and return the same value and error with replayed=true.
// Both the value and the error are cached forever (no TTL/eviction here),
// so a failed fn is replayed as the same error, never re-run.
// An empty key runs fn directly (replayed=false, nothing cached).
func (s *IdempotencyStore) Execute(key string, fn func() (any, error)) (value any, replayed bool, err error) {
	if fn == nil {
		return nil, false, errors.New("resilience: nil fn")
	}
	if key == "" {
		v, e := fn()
		return v, false, e
	}
	s.mu.Lock()
	if s.entries == nil {
		s.entries = make(map[string]*idemEntry)
	}
	if existing, ok := s.entries[key]; ok {
		s.mu.Unlock()
		<-existing.done
		return existing.value, true, existing.err
	}
	entry := &idemEntry{done: make(chan struct{})}
	s.entries[key] = entry
	s.mu.Unlock()

	// Run outside the lock: duplicates wait on done, other keys proceed.
	entry.value, entry.err = fn()
	close(entry.done)
	return entry.value, false, entry.err
}

// Len returns the number of cached keys.
func (s *IdempotencyStore) Len() int {
	s.mu.Lock()
	defer s.mu.Unlock()
	return len(s.entries)
}

// Policy configures CallWithPolicy. Any field may be zero/nil:
// MaxAttempts <= 0 means 3 total attempts (including the first),
// Budget/Breaker nil disables them, Sleep nil means a real
// context-aware sleep, and Rand nil is handled by Backoff.Delay.
type Policy struct {
	MaxAttempts int
	Backoff     Backoff
	Budget      *RetryBudget
	Breaker     *CircuitBreaker
	Sleep       func(time.Duration)
	Rand        *rand.Rand
}

// CallWithPolicy runs op under p:
//
//   - The breaker admits the logical call once (ErrCircuitOpen if not).
//   - Permanent errors return immediately, still recording one OnFailure.
//   - Temporary errors retry up to MaxAttempts TOTAL attempts (first try
//     plus retries). Before each retry the budget must Allow (using the
//     real clock); exhaustion returns the last error.
//   - Between attempts it sleeps Backoff.Delay(attempt-1, p.Rand) — via
//     p.Sleep if set (tests inject a recorder), else a real sleep that
//     also stops on ctx cancellation.
//   - A cancelled/aborted call records one OnFailure and returns ctx.Err().
//   - The breaker sees exactly one OnSuccess or one OnFailure per call.
func CallWithPolicy(ctx context.Context, op func(context.Context) error, p Policy) error {
	if ctx == nil {
		ctx = context.Background()
	}
	if op == nil {
		return errors.New("resilience: nil op")
	}
	maxAttempts := p.MaxAttempts
	if maxAttempts <= 0 {
		maxAttempts = 3
	}
	if p.Breaker != nil && !p.Breaker.Allow() {
		return ErrCircuitOpen
	}
	fail := func(err error) error {
		if p.Breaker != nil {
			p.Breaker.OnFailure()
		}
		return err
	}
	for attempt := 1; attempt <= maxAttempts; attempt++ {
		if err := ctx.Err(); err != nil {
			return fail(err)
		}
		err := op(ctx)
		if err == nil {
			if p.Breaker != nil {
				p.Breaker.OnSuccess()
			}
			return nil
		}
		if IsPermanent(err) {
			return fail(err)
		}
		if attempt == maxAttempts {
			return fail(err)
		}
		if p.Budget != nil && !p.Budget.Allow(time.Now()) {
			return fail(err)
		}
		delay := p.Backoff.Delay(attempt-1, p.Rand)
		if p.Sleep != nil {
			p.Sleep(delay)
		} else if delay > 0 {
			timer := time.NewTimer(delay)
			select {
			case <-ctx.Done():
				timer.Stop()
				return fail(ctx.Err())
			case <-timer.C:
			}
		}
	}
	return nil // unreachable: every iteration returns or continues
}
