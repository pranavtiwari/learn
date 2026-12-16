package lb

import (
	"io"
	"math"
	"math/rand"
	"net"
	"net/http"
	"net/url"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

type bucket struct {
	tokens float64
	last   time.Time
}

// TokenBucketLimiter enforces per-tenant token-bucket rate limits.
type TokenBucketLimiter struct {
	mu      sync.Mutex
	rate    float64
	burst   float64
	clock   func() time.Time
	buckets map[string]*bucket
}

// NewTokenBucketLimiter constructs a limiter refilling at ratePerSec up to burst tokens.
func NewTokenBucketLimiter(ratePerSec, burst float64, clock func() time.Time) *TokenBucketLimiter {
	if clock == nil {
		clock = time.Now
	}
	return &TokenBucketLimiter{
		rate:    ratePerSec,
		burst:   burst,
		clock:   clock,
		buckets: make(map[string]*bucket),
	}
}

// Allow checks and consumes 1 token for tenant.
func (l *TokenBucketLimiter) Allow(tenant string) bool {
	return l.AllowN(tenant, 1.0)
}

// AllowN checks and consumes n tokens for tenant.
func (l *TokenBucketLimiter) AllowN(tenant string, n float64) bool {
	if math.IsNaN(n) || n < 0 {
		return false
	}
	l.mu.Lock()
	defer l.mu.Unlock()

	now := l.clock()
	b, ok := l.buckets[tenant]
	if !ok {
		b = &bucket{tokens: l.burst, last: now}
		l.buckets[tenant] = b
	} else {
		elapsed := now.Sub(b.last).Seconds()
		if elapsed > 0 {
			b.tokens = math.Min(l.burst, b.tokens+elapsed*l.rate)
			b.last = now
		}
	}

	if b.tokens+1e-9 >= n {
		b.tokens = math.Max(0, b.tokens-n)
		return true
	}
	return false
}

// BackendConfig defines an upstream backend server.
type BackendConfig struct {
	ID          string
	URL         string
	Transport   http.RoundTripper
	HealthCheck func() bool
}

const (
	ewmaBaselineMs = 0.1
	ewmaMaxMs      = 1000.0
	ewmaDecayTauS  = 0.1
)

type backendState struct {
	id          string
	targetURL   *url.URL
	transport   http.RoundTripper
	healthCheck func() bool
	healthy     atomic.Bool
	active      atomic.Int64

	mu         sync.Mutex
	ewmaMs     float64
	lastUpdate time.Time
}

func (b *backendState) decayedEWMA(now time.Time) float64 {
	if b.ewmaMs <= 0 {
		return ewmaBaselineMs
	}
	ewma := b.ewmaMs
	if !b.lastUpdate.IsZero() {
		if elapsed := now.Sub(b.lastUpdate).Seconds(); elapsed > 0 {
			ewma *= math.Exp(-elapsed / ewmaDecayTauS)
		}
	}
	if ewma < ewmaBaselineMs {
		return ewmaBaselineMs
	}
	return ewma
}

func (b *backendState) recordLatency(d time.Duration) {
	ms := float64(d.Microseconds()) / 1000.0
	if ms < ewmaBaselineMs {
		ms = ewmaBaselineMs
	}
	if ms > ewmaMaxMs {
		ms = ewmaMaxMs
	}
	now := time.Now()
	b.mu.Lock()
	if b.ewmaMs == 0 {
		b.ewmaMs = ms
	} else {
		const alpha = 0.3
		prev := b.decayedEWMA(now)
		b.ewmaMs = alpha*ms + (1.0-alpha)*prev
	}
	b.lastUpdate = now
	b.mu.Unlock()
}

func (b *backendState) cost() float64 {
	active := float64(b.active.Load() + 1)
	now := time.Now()
	b.mu.Lock()
	ewma := b.decayedEWMA(now)
	b.mu.Unlock()
	return active * ewma
}

// LoadBalancer is an L7 reverse proxy with P2C load balancing and rate limiting.
type LoadBalancer struct {
	backends []*backendState
	limiter  *TokenBucketLimiter
	rngMu    sync.Mutex
	rng      *rand.Rand
}

// NewLoadBalancer initializes a LoadBalancer over backends.
func NewLoadBalancer(backends []BackendConfig, limiter *TokenBucketLimiter, rng *rand.Rand) *LoadBalancer {
	if rng == nil {
		rng = rand.New(rand.NewSource(42))
	}
	states := make([]*backendState, 0, len(backends))
	for _, cfg := range backends {
		var target *url.URL
		if parsed, err := url.Parse(cfg.URL); err == nil && parsed.Scheme != "" && parsed.Host != "" {
			target = parsed
		}
		tr := cfg.Transport
		if tr == nil {
			tr = http.DefaultTransport
		}
		st := &backendState{
			id:          cfg.ID,
			targetURL:   target,
			transport:   tr,
			healthCheck: cfg.HealthCheck,
		}
		st.healthy.Store(true)
		states = append(states, st)
	}
	return &LoadBalancer{
		backends: states,
		limiter:  limiter,
		rng:      rng,
	}
}

// RunHealthChecks executes HealthCheck callbacks for all backends and updates health state.
func (lb *LoadBalancer) RunHealthChecks() {
	for _, b := range lb.backends {
		if b.healthCheck != nil {
			b.healthy.Store(b.healthCheck())
		}
	}
}

func (lb *LoadBalancer) pickBackend() *backendState {
	healthy := make([]*backendState, 0, len(lb.backends))
	for _, b := range lb.backends {
		if b.healthy.Load() {
			healthy = append(healthy, b)
		}
	}
	if len(healthy) == 0 {
		return nil
	}
	if len(healthy) == 1 {
		return healthy[0]
	}

	lb.rngMu.Lock()
	i := lb.rng.Intn(len(healthy))
	j := lb.rng.Intn(len(healthy) - 1)
	if j >= i {
		j++
	}
	lb.rngMu.Unlock()

	b1, b2 := healthy[i], healthy[j]
	if b1.cost() <= b2.cost() {
		return b1
	}
	return b2
}

var hopByHopHeaders = []string{
	"Connection",
	"Keep-Alive",
	"Proxy-Authenticate",
	"Proxy-Authorization",
	"Te",
	"Trailer",
	"Transfer-Encoding",
	"Upgrade",
}

func stripHopByHop(h http.Header) {
	for _, v := range h.Values("Connection") {
		for _, field := range strings.Split(v, ",") {
			if f := strings.TrimSpace(field); f != "" {
				h.Del(f)
			}
		}
	}
	for _, hdr := range hopByHopHeaders {
		h.Del(hdr)
	}
}

func singleJoiningSlash(a, b string) string {
	aslash := strings.HasSuffix(a, "/")
	bslash := strings.HasPrefix(b, "/")
	switch {
	case aslash && bslash:
		return a + b[1:]
	case !aslash && !bslash:
		return a + "/" + b
	}
	return a + b
}

func joinURLPath(base, req *url.URL) (path, rawPath string) {
	if base.RawPath == "" && req.RawPath == "" {
		return singleJoiningSlash(base.Path, req.Path), ""
	}
	basePath := base.EscapedPath()
	reqPath := req.EscapedPath()
	fullEscaped := singleJoiningSlash(basePath, reqPath)
	return singleJoiningSlash(base.Path, req.Path), fullEscaped
}

// ServeHTTP rate-limits, selects a healthy backend via P2C, and proxies the request.
func (lb *LoadBalancer) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	if lb.limiter != nil {
		tenant := r.Header.Get("X-Tenant-ID")
		if tenant == "" {
			host, _, err := net.SplitHostPort(r.RemoteAddr)
			if err != nil {
				tenant = r.RemoteAddr
			} else {
				tenant = host
			}
		}
		if !lb.limiter.Allow(tenant) {
			http.Error(w, "rate limit exceeded", http.StatusTooManyRequests)
			return
		}
	}

	b := lb.pickBackend()
	if b == nil {
		http.Error(w, "no healthy backends", http.StatusServiceUnavailable)
		return
	}
	if b.targetURL == nil {
		http.Error(w, "invalid backend URL", http.StatusBadGateway)
		return
	}

	outReq := r.Clone(r.Context())
	outReq.RequestURI = ""
	outReq.URL.Scheme = b.targetURL.Scheme
	outReq.URL.Host = b.targetURL.Host
	if b.targetURL.Path != "" && b.targetURL.Path != "/" {
		outReq.URL.Path, outReq.URL.RawPath = joinURLPath(b.targetURL, outReq.URL)
	}
	stripHopByHop(outReq.Header)

	if r.Host != "" && outReq.Header.Get("X-Forwarded-Host") == "" {
		outReq.Header.Set("X-Forwarded-Host", r.Host)
	}
	clientIP := r.RemoteAddr
	if host, _, err := net.SplitHostPort(r.RemoteAddr); err == nil {
		clientIP = host
	}
	if clientIP != "" {
		if priors := outReq.Header.Values("X-Forwarded-For"); len(priors) > 0 {
			outReq.Header.Set("X-Forwarded-For", strings.Join(priors, ", ")+", "+clientIP)
		} else {
			outReq.Header.Set("X-Forwarded-For", clientIP)
		}
	}

	b.active.Add(1)
	defer b.active.Add(-1)
	start := time.Now()
	resp, err := b.transport.RoundTrip(outReq)
	elapsed := time.Since(start)

	if err != nil {
		b.recordLatency(50 * time.Millisecond)
		http.Error(w, "upstream error", http.StatusBadGateway)
		return
	}
	defer resp.Body.Close()
	b.recordLatency(elapsed)

	respHdr := resp.Header.Clone()
	stripHopByHop(respHdr)
	for k, vals := range respHdr {
		for _, v := range vals {
			w.Header().Add(k, v)
		}
	}
	w.WriteHeader(resp.StatusCode)
	_, _ = io.Copy(w, resp.Body)
}
