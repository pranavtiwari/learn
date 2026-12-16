package tailscale

import (
	"context"
	"errors"
	"math"
	"sort"
	"sync"
	"sync/atomic"
	"time"
)

var (
	// ErrOverloaded is returned immediately when LoadShedder has no available concurrency slots.
	ErrOverloaded = errors.New("load shedder: overloaded")
	// ErrInsufficientReplicas is returned when FanOut cannot meet minRequired successful responses.
	ErrInsufficientReplicas = errors.New("insufficient successful responses")
)

// Percentile computes the p-th nearest-rank percentile (0..100) of samples
// without mutating the input slice. Returns 0 for an empty slice.
func Percentile(samples []time.Duration, p float64) time.Duration {
	if len(samples) == 0 {
		return 0
	}
	sorted := make([]time.Duration, len(samples))
	copy(sorted, samples)
	sort.Slice(sorted, func(i, j int) bool { return sorted[i] < sorted[j] })

	if p <= 0 {
		return sorted[0]
	}
	if p >= 100 {
		return sorted[len(sorted)-1]
	}
	idx := int(math.Ceil((p/100.0)*float64(len(sorted)))) - 1
	if idx < 0 {
		idx = 0
	}
	if idx >= len(sorted) {
		idx = len(sorted) - 1
	}
	return sorted[idx]
}

// HedgeBudget is a thread-safe request-proportional token bucket that prevents
// hedged requests from triggering retry storms during widespread slowdowns.
type HedgeBudget struct {
	mu               sync.Mutex
	tokens           float64
	maxTokens        float64
	refillPerRequest float64
}

// NewHedgeBudget creates a HedgeBudget starting full at maxTokens.
func NewHedgeBudget(maxTokens float64, refillPerRequest float64) *HedgeBudget {
	if maxTokens < 0 {
		maxTokens = 0
	}
	if refillPerRequest < 0 {
		refillPerRequest = 0
	}
	return &HedgeBudget{
		tokens:           maxTokens,
		maxTokens:        maxTokens,
		refillPerRequest: refillPerRequest,
	}
}

// RecordRequest adds refillPerRequest tokens, capped at maxTokens.
func (b *HedgeBudget) RecordRequest() {
	b.mu.Lock()
	defer b.mu.Unlock()
	b.tokens += b.refillPerRequest
	if b.tokens > b.maxTokens {
		b.tokens = b.maxTokens
	}
}

// TryAcquire consumes 1.0 token if available and returns true; otherwise returns false.
func (b *HedgeBudget) TryAcquire() bool {
	b.mu.Lock()
	defer b.mu.Unlock()
	if b.tokens+1e-12 < 1.0 {
		return false
	}
	b.tokens -= 1.0
	if b.tokens < 0 {
		b.tokens = 0
	}
	return true
}

// Tokens returns the current token balance.
func (b *HedgeBudget) Tokens() float64 {
	b.mu.Lock()
	defer b.mu.Unlock()
	return b.tokens
}

// LoadShedder bounds concurrent in-flight executions and fails fast with ErrOverloaded.
type LoadShedder struct {
	sem      chan struct{}
	rejected atomic.Int64
}

// NewLoadShedder creates a LoadShedder allowing at most maxInFlight concurrent calls.
// If maxInFlight <= 0, defaults to 1.
func NewLoadShedder(maxInFlight int) *LoadShedder {
	if maxInFlight <= 0 {
		maxInFlight = 1
	}
	return &LoadShedder{
		sem: make(chan struct{}, maxInFlight),
	}
}

// Execute runs fn if a concurrency slot is immediately available, or returns
// ("", ErrOverloaded) without blocking.
func (ls *LoadShedder) Execute(ctx context.Context, fn func(context.Context) (string, error)) (string, error) {
	if err := ctx.Err(); err != nil {
		return "", err
	}
	select {
	case ls.sem <- struct{}{}:
		defer func() { <-ls.sem }()
		return fn(ctx)
	default:
		ls.rejected.Add(1)
		return "", ErrOverloaded
	}
}

// InFlight returns the number of currently executing requests.
func (ls *LoadShedder) InFlight() int {
	return len(ls.sem)
}

// Rejected returns the total number of requests shed due to overload.
func (ls *LoadShedder) Rejected() int64 {
	return ls.rejected.Load()
}

// BackendFunc executes a request against a specific replica index.
type BackendFunc func(ctx context.Context, replica int) (string, error)

// HedgedConfig configures HedgedClient behavior.
type HedgedConfig struct {
	HedgeDelay time.Duration
	MaxHedges  int
	Budget     *HedgeBudget // Optional; nil means unlimited hedging
}

// HedgedClient issues hedged read requests to distinct replicas when a primary
// request exceeds HedgeDelay or fails early, canceling losing requests immediately.
type HedgedClient struct {
	replicas int
	cfg      HedgedConfig
	next     atomic.Uint64
}

// NewHedgedClient creates a HedgedClient across replicas (>= 1).
func NewHedgedClient(replicas int, cfg HedgedConfig) *HedgedClient {
	if replicas <= 0 {
		replicas = 1
	}
	if cfg.MaxHedges < 0 {
		cfg.MaxHedges = 0
	}
	return &HedgedClient{
		replicas: replicas,
		cfg:      cfg,
	}
}

type attemptResult struct {
	val string
	err error
}

// Do executes fn against a primary replica and launches hedged requests to distinct
// replicas after HedgeDelay (or immediately on primary error) while budget permits.
func (c *HedgedClient) Do(ctx context.Context, fn BackendFunc) (string, error) {
	if err := ctx.Err(); err != nil {
		return "", err
	}
	if c.cfg.Budget != nil {
		c.cfg.Budget.RecordRequest()
	}

	maxHedges := c.cfg.MaxHedges
	if maxHedges > c.replicas-1 {
		maxHedges = c.replicas - 1
	}
	maxAttempts := 1 + maxHedges

	start := int((c.next.Add(1) - 1) % uint64(c.replicas))
	runCtx, cancel := context.WithCancel(ctx)
	defer cancel()

	resCh := make(chan attemptResult, maxAttempts)
	launch := func(attempt int) {
		replica := (start + attempt) % c.replicas
		go func() {
			val, err := fn(runCtx, replica)
			resCh <- attemptResult{val: val, err: err}
		}()
	}

	launch(0)
	inFlight := 1
	launchedHedges := 0
	var lastErr error

	var timer *time.Timer
	var timerCh <-chan time.Time
	resetTimer := func() {
		if launchedHedges >= maxHedges {
			if timer != nil {
				timer.Stop()
				timerCh = nil
			}
			return
		}
		if c.cfg.HedgeDelay <= 0 {
			ch := make(chan time.Time, 1)
			ch <- time.Now()
			timerCh = ch
			return
		}
		if timer == nil {
			timer = time.NewTimer(c.cfg.HedgeDelay)
		} else {
			if !timer.Stop() {
				select {
				case <-timer.C:
				default:
				}
			}
			timer.Reset(c.cfg.HedgeDelay)
		}
		timerCh = timer.C
	}

	resetTimer()
	defer func() {
		if timer != nil {
			timer.Stop()
		}
	}()

	tryLaunchHedge := func() bool {
		if launchedHedges >= maxHedges {
			return false
		}
		if c.cfg.Budget != nil && !c.cfg.Budget.TryAcquire() {
			// Budget exhausted: stop scheduling further hedges for this request.
			launchedHedges = maxHedges
			return false
		}
		launchedHedges++
		launch(launchedHedges)
		inFlight++
		return true
	}

	for inFlight > 0 {
		select {
		case <-ctx.Done():
			return "", ctx.Err()
		case res := <-resCh:
			inFlight--
			if res.err == nil {
				return res.val, nil
			}
			lastErr = res.err
			// Fast-failover: immediately try next replica if budget/hedges remain.
			tryLaunchHedge()
			resetTimer()
		case <-timerCh:
			timerCh = nil
			if tryLaunchHedge() {
				resetTimer()
			}
		}
	}

	if lastErr != nil {
		return "", lastErr
	}
	return "", ErrInsufficientReplicas
}

// FanOut queries all shards concurrently and returns as soon as minRequired shards
// succeed (canceling slower stragglers), or fails fast with ErrInsufficientReplicas
// if reaching minRequired becomes impossible.
func FanOut(ctx context.Context, shards int, minRequired int, fn func(ctx context.Context, shard int) (string, error)) ([]string, error) {
	if minRequired <= 0 {
		return []string{}, nil
	}
	if shards <= 0 || minRequired > shards {
		return nil, ErrInsufficientReplicas
	}
	if err := ctx.Err(); err != nil {
		return nil, err
	}

	runCtx, cancel := context.WithCancel(ctx)
	defer cancel()

	ch := make(chan attemptResult, shards)
	for s := 0; s < shards; s++ {
		shardID := s
		go func() {
			val, err := fn(runCtx, shardID)
			ch <- attemptResult{val: val, err: err}
		}()
	}

	results := make([]string, 0, minRequired)
	failures := 0
	for i := 0; i < shards; i++ {
		select {
		case <-ctx.Done():
			return nil, ctx.Err()
		case res := <-ch:
			if res.err == nil {
				results = append(results, res.val)
				if len(results) >= minRequired {
					return results, nil
				}
			} else {
				failures++
				if shards-failures < minRequired {
					return nil, ErrInsufficientReplicas
				}
			}
		}
	}
	return nil, ErrInsufficientReplicas
}
