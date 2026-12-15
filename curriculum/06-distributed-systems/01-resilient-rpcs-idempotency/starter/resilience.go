package resilience

import (
	"context"
	"errors"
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

// Permanent wraps err as a permanent error. Permanent(nil) returns nil.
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
	return false // TODO: implement with errors.As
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
// cap = min(Max, Base*Factor^attempt), using rnd for the draw.
// A negative attempt is treated as 0. A nil rnd must not panic.
func (b Backoff) Delay(attempt int, rnd *rand.Rand) time.Duration {
	return 0 // TODO: implement full jitter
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
// purging stamps older than the window) still has room.
func (b *RetryBudget) Allow(now time.Time) bool {
	return false // TODO: implement sliding-window budget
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
	return "unknown" // TODO: implement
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

// State returns the current state, lazily transitioning Open -> HalfOpen
// once the cooldown has elapsed.
func (cb *CircuitBreaker) State() CircuitState {
	return Closed // TODO: implement
}

// Allow reports whether a call may proceed. Closed always allows. Open
// rejects until the cooldown elapses (then it becomes HalfOpen). HalfOpen
// allows while fewer than HalfOpenProbes probes are in flight; admitting
// a probe counts as in flight until OnSuccess/OnFailure.
func (cb *CircuitBreaker) Allow() bool {
	return false // TODO: implement
}

// OnSuccess records a successful call. In HalfOpen a single success
// closes the breaker and clears failures. In Closed it does not reset
// the sliding failure window.
func (cb *CircuitBreaker) OnSuccess() {
	// TODO: implement
}

// OnFailure records a failed call: prune failures older than Window,
// append now, and open the breaker at FailureThreshold failures in the
// window. A failure in HalfOpen reopens the breaker.
func (cb *CircuitBreaker) OnFailure() {
	// TODO: implement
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

// Execute runs fn exactly once per non-empty key. The first caller runs
// fn without holding the store mutex and returns replayed=false;
// concurrent or later callers wait for that result and return it with
// replayed=true. An empty key runs fn directly (replayed=false, no caching).
func (s *IdempotencyStore) Execute(key string, fn func() (any, error)) (value any, replayed bool, err error) {
	return nil, false, ErrNotImplemented // TODO: implement
}

// Len returns the number of cached keys.
func (s *IdempotencyStore) Len() int {
	return 0 // TODO: implement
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

// CallWithPolicy runs op under p: breaker admission once per call,
// permanent errors return immediately (still recording one breaker
// failure), temporary errors retry up to MaxAttempts total attempts
// gated by the retry budget and slept off with full-jitter backoff.
// The breaker sees exactly one OnSuccess or one OnFailure per call.
func CallWithPolicy(ctx context.Context, op func(context.Context) error, p Policy) error {
	return ErrNotImplemented // TODO: implement
}
