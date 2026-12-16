package gateway

import (
	"crypto/subtle"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

const (
	AdminConfigPath  = "/__gateway/config"
	APIKeyHeader     = "X-Api-Key"
	AdminTokenHeader = "X-Admin-Token"
	TenantHeader     = "X-Tenant-Id"
	TraceParent      = "X-Traceparent"
)

var HistogramBoundsMs = []float64{1, 5, 10, 25, 50, 100, 250, 500, 1000}

// RouteMetrics aggregates one route's outcomes.
type RouteMetrics struct {
	Requests    int64
	Errors      int64
	RateLimited int64
	Buckets     []uint64
}

// AccessLog is one structured request record.
type AccessLog struct {
	RouteID   string
	TenantID  string
	Status    int
	LatencyMs float64
	TraceID   string
}

type tenantLimiter struct {
	mu     sync.Mutex
	tokens float64
	last   time.Time
	rate   float64
	burst  float64
}

func newTenantLimiter(rate, burst float64, now time.Time) *tenantLimiter {
	return &tenantLimiter{tokens: burst, last: now, rate: rate, burst: burst}
}

func (l *tenantLimiter) Allow(now time.Time) bool {
	l.mu.Lock()
	defer l.mu.Unlock()
	if elapsed := now.Sub(l.last).Seconds(); elapsed > 0 {
		l.tokens += elapsed * l.rate
		if l.tokens > l.burst {
			l.tokens = l.burst
		}
		l.last = now
	}
	if l.tokens >= 1 {
		l.tokens--
		return true
	}
	return false
}

type breakerState int

const (
	breakerClosed breakerState = iota
	breakerOpen
	breakerHalfOpen
)

type circuitBreaker struct {
	mu            sync.Mutex
	failures      int
	state         breakerState
	probeInFlight bool
	openedAt      time.Time
	threshold     int
	cooldown      time.Duration
}

func (b *circuitBreaker) Allow(now time.Time) bool {
	b.mu.Lock()
	defer b.mu.Unlock()
	switch b.state {
	case breakerClosed:
		return true
	case breakerOpen:
		if now.Sub(b.openedAt) >= b.cooldown {
			b.state = breakerHalfOpen
			b.probeInFlight = true
			return true
		}
		return false
	default: // half-open: one probe at a time
		if b.probeInFlight {
			return false
		}
		b.probeInFlight = true
		return true
	}
}

func (b *circuitBreaker) Record(success bool, now time.Time) {
	b.mu.Lock()
	defer b.mu.Unlock()
	if success {
		b.failures = 0
		b.state = breakerClosed
		b.probeInFlight = false
		return
	}
	b.failures++
	b.probeInFlight = false
	if b.state == breakerHalfOpen || b.failures >= b.threshold {
		b.state = breakerOpen
		b.openedAt = now
	}
}

// Gateway is the data-plane HTTP handler plus the admin endpoint.
type Gateway struct {
	cp               *ControlPlane
	secret           string
	transport        http.RoundTripper
	clockMu          sync.RWMutex
	clock            func() time.Time
	failureThreshold int
	cooldown         time.Duration
	globalLimit      int

	limitersMu     sync.Mutex
	limiters       map[string]*tenantLimiter
	lastLimiterVer uint64
	concMu         sync.Mutex
	tenantInflight map[string]int
	globalInflight int
	breakersMu     sync.Mutex
	breakers       map[string]*circuitBreaker
	metricsMu      sync.Mutex
	metrics        map[string]*RouteMetrics
	logs           []AccessLog
	traceCounter   atomic.Uint64
}

func NewGateway(cp *ControlPlane, secret string) *Gateway {
	return &Gateway{
		cp:               cp,
		secret:           secret,
		transport:        http.DefaultTransport,
		clock:            time.Now,
		failureThreshold: 3,
		cooldown:         30 * time.Second,
		globalLimit:      256,
		limiters:         map[string]*tenantLimiter{},
		tenantInflight:   map[string]int{},
		breakers:         map[string]*circuitBreaker{},
		metrics:          map[string]*RouteMetrics{},
	}
}

// SetClock overrides the clock used for rate limiting, breaker cooldowns, and token checks.
func (g *Gateway) SetClock(fn func() time.Time) {
	if fn != nil {
		g.clockMu.Lock()
		g.clock = fn
		g.clockMu.Unlock()
	}
}

func (g *Gateway) now() time.Time {
	g.clockMu.RLock()
	fn := g.clock
	g.clockMu.RUnlock()
	if fn == nil {
		return time.Now()
	}
	return fn()
}

// SetGlobalLimit sets the global in-flight concurrency cap used for bulkhead shedding.
func (g *Gateway) SetGlobalLimit(limit int) {
	g.concMu.Lock()
	defer g.concMu.Unlock()
	g.globalLimit = limit
}

func (g *Gateway) limiterFor(t Tenant, snap *Snapshot) *tenantLimiter {
	g.limitersMu.Lock()
	defer g.limitersMu.Unlock()
	if snap != nil && snap.Version > g.lastLimiterVer {
		active := make(map[string]struct{}, len(snap.Config.Tenants))
		for _, ct := range snap.Config.Tenants {
			active[ct.ID] = struct{}{}
		}
		for id := range g.limiters {
			if _, ok := active[id]; !ok {
				delete(g.limiters, id)
			}
		}
		g.lastLimiterVer = snap.Version
	}
	if l, ok := g.limiters[t.ID]; ok && l.rate == t.RatePerSec && l.burst == t.Burst {
		return l
	}
	l := newTenantLimiter(t.RatePerSec, t.Burst, g.now())
	g.limiters[t.ID] = l
	return l
}

func (g *Gateway) breakerFor(routeID string) *circuitBreaker {
	g.breakersMu.Lock()
	defer g.breakersMu.Unlock()
	b, ok := g.breakers[routeID]
	if !ok {
		b = &circuitBreaker{threshold: g.failureThreshold, cooldown: g.cooldown}
		g.breakers[routeID] = b
	}
	return b
}

// tryAcquire enforces per-tenant bulkheads, priority shedding, and the
// global cap. Returns a release func, or (nil, status) to reject.
func (g *Gateway) tryAcquire(t Tenant) (func(), int) {
	g.concMu.Lock()
	defer g.concMu.Unlock()
	if t.MaxConcurrent > 0 && g.tenantInflight[t.ID] >= t.MaxConcurrent {
		return nil, http.StatusTooManyRequests
	}
	if t.Priority == 0 && g.globalLimit > 0 && g.globalInflight >= (g.globalLimit*4)/5 {
		return nil, http.StatusServiceUnavailable
	}
	if g.globalLimit > 0 && g.globalInflight >= g.globalLimit {
		return nil, http.StatusServiceUnavailable
	}
	g.tenantInflight[t.ID]++
	g.globalInflight++
	released := false
	return func() {
		g.concMu.Lock()
		defer g.concMu.Unlock()
		if released {
			return
		}
		released = true
		g.tenantInflight[t.ID]--
		g.globalInflight--
	}, 0
}

func (g *Gateway) authenticate(r *http.Request, snap *Snapshot) (Tenant, error) {
	now := g.now()
	if auth := r.Header.Get("Authorization"); strings.HasPrefix(auth, "Bearer ") {
		tenantID, err := VerifyToken(g.secret, strings.TrimSpace(strings.TrimPrefix(auth, "Bearer ")), now)
		if err != nil {
			return Tenant{}, err
		}
		for _, t := range snap.Config.Tenants {
			if t.ID == tenantID {
				return t, nil
			}
		}
		return Tenant{}, ErrUnauthorized
	}
	key := r.Header.Get(APIKeyHeader)
	if key == "" {
		return Tenant{}, ErrUnauthorized
	}
	for _, t := range snap.Config.Tenants {
		if subtle.ConstantTimeCompare([]byte(key), []byte(t.APIKey)) == 1 {
			return t, nil
		}
	}
	return Tenant{}, ErrUnauthorized
}

func matchRoute(routes []Route, path string) *Route {
	var best *Route
	for i := range routes {
		r := &routes[i]
		matched := path == r.PathPrefix ||
			(strings.HasSuffix(r.PathPrefix, "/") && strings.HasPrefix(path, r.PathPrefix)) ||
			strings.HasPrefix(path, r.PathPrefix+"/")
		if matched {
			if best == nil || len(r.PathPrefix) > len(best.PathPrefix) {
				best = r
			}
		}
	}
	return best
}

func contains(list []string, s string) bool {
	for _, v := range list {
		if v == s {
			return true
		}
	}
	return false
}

func writeJSON(w http.ResponseWriter, status int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(v)
}

func writeErr(w http.ResponseWriter, status int, msg string) {
	writeJSON(w, status, map[string]string{"error": msg})
}

var hopByHop = map[string]bool{
	"connection": true, "keep-alive": true, "proxy-authenticate": true,
	"proxy-authorization": true, "te": true, "trailers": true, "transfer-encoding": true,
	"upgrade": true, "content-length": true,
}

func copyHeaders(dst, src http.Header) {
	for k, vs := range src {
		if hopByHop[strings.ToLower(k)] {
			continue
		}
		for _, v := range vs {
			dst.Add(k, v)
		}
	}
}

func (g *Gateway) record(routeID, tenantID string, status int, latency time.Duration, traceID string) {
	ms := float64(latency) / float64(time.Millisecond)
	g.metricsMu.Lock()
	defer g.metricsMu.Unlock()
	m, ok := g.metrics[routeID]
	if !ok {
		m = &RouteMetrics{Buckets: make([]uint64, len(HistogramBoundsMs)+1)}
		g.metrics[routeID] = m
	}
	m.Requests++
	if status >= 500 {
		m.Errors++
	}
	if status == http.StatusTooManyRequests {
		m.RateLimited++
	}
	bucket := len(HistogramBoundsMs)
	for i, bound := range HistogramBoundsMs {
		if ms < bound {
			bucket = i
			break
		}
	}
	m.Buckets[bucket]++
	g.logs = append(g.logs, AccessLog{
		RouteID: routeID, TenantID: tenantID, Status: status,
		LatencyMs: ms, TraceID: traceID,
	})
	if len(g.logs) > 1024 {
		g.logs = append([]AccessLog(nil), g.logs[len(g.logs)-1024:]...)
	}
}

// Metrics returns a deep copy of per-route metrics.
func (g *Gateway) Metrics() map[string]RouteMetrics {
	g.metricsMu.Lock()
	defer g.metricsMu.Unlock()
	out := make(map[string]RouteMetrics, len(g.metrics))
	for id, m := range g.metrics {
		cp := *m
		cp.Buckets = append([]uint64(nil), m.Buckets...)
		out[id] = cp
	}
	return out
}

// AccessLogs returns a copy of the bounded access log (oldest first).
func (g *Gateway) AccessLogs() []AccessLog {
	g.metricsMu.Lock()
	defer g.metricsMu.Unlock()
	return append([]AccessLog(nil), g.logs...)
}

func (g *Gateway) handleAdmin(w http.ResponseWriter, r *http.Request) {
	switch r.Method {
	case http.MethodGet:
		snap := g.cp.Snapshot()
		for i := range snap.Config.Tenants {
			snap.Config.Tenants[i].APIKey = "[REDACTED]"
		}
		writeJSON(w, http.StatusOK, map[string]any{"version": snap.Version, "config": snap.Config})
	case http.MethodPut, http.MethodPost:
		tok := r.Header.Get(AdminTokenHeader)
		if subtle.ConstantTimeCompare([]byte(tok), []byte(g.secret)) != 1 {
			writeErr(w, http.StatusUnauthorized, "unauthorized")
			return
		}
		var cfg Config
		if err := json.NewDecoder(r.Body).Decode(&cfg); err != nil {
			writeErr(w, http.StatusBadRequest, "invalid config json")
			return
		}
		snap, err := g.cp.Update(cfg)
		if errors.Is(err, ErrStaleConfig) {
			writeErr(w, http.StatusConflict, "stale config version")
			return
		}
		if err != nil {
			writeErr(w, http.StatusBadRequest, "invalid config")
			return
		}
		writeJSON(w, http.StatusOK, map[string]any{"version": snap.Version})
	default:
		w.Header().Set("Allow", "GET, PUT, POST")
		writeErr(w, http.StatusMethodNotAllowed, "method not allowed")
	}
}

func (g *Gateway) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	if r.URL.Path == AdminConfigPath {
		g.handleAdmin(w, r)
		return
	}
	start := g.now()
	traceID := r.Header.Get(TraceParent)
	if traceID == "" {
		traceID = fmt.Sprintf("trace-%d", g.traceCounter.Add(1))
	}
	status := http.StatusInternalServerError
	routeID, tenantID := "", ""
	// Record exactly once for every matched-route request, on all exits.
	recorded := false
	record := func(st int) {
		if recorded || routeID == "" {
			return
		}
		recorded = true
		g.record(routeID, tenantID, st, g.now().Sub(start), traceID)
	}
	defer func() { record(status) }()

	lease := g.cp.Acquire()
	defer lease.Release()
	snap := lease.raw()
	if snap == nil {
		status = http.StatusNotFound
		writeErr(w, status, "route not found")
		return
	}

	route := matchRoute(snap.Config.Routes, r.URL.Path)
	if route == nil {
		status = http.StatusNotFound
		writeErr(w, status, "route not found")
		return
	}
	routeID = route.ID
	if len(route.Methods) > 0 && !contains(route.Methods, r.Method) {
		w.Header().Set("Allow", strings.Join(route.Methods, ", "))
		status = http.StatusMethodNotAllowed
		writeErr(w, status, "method not allowed")
		return
	}
	tenant, err := g.authenticate(r, snap)
	if err != nil {
		status = http.StatusUnauthorized
		writeErr(w, status, "unauthorized")
		return
	}
	tenantID = tenant.ID
	if !g.limiterFor(tenant, snap).Allow(g.now()) {
		w.Header().Set("Retry-After", "1")
		status = http.StatusTooManyRequests
		writeErr(w, status, "rate limited")
		return
	}
	release, rejectStatus := g.tryAcquire(tenant)
	if rejectStatus != 0 {
		status = rejectStatus
		writeErr(w, status, "rejected: bulkhead or shedding")
		return
	}
	defer release()

	breaker := g.breakerFor(route.ID)
	if !breaker.Allow(g.now()) {
		status = http.StatusServiceUnavailable
		writeErr(w, status, "circuit breaker open")
		return
	}

	base, err := url.Parse(route.Upstream)
	if err != nil {
		status = http.StatusBadGateway
		writeErr(w, status, "bad upstream")
		return
	}
	upstreamPath := r.URL.Path
	if route.StripPrefix {
		upstreamPath = strings.TrimPrefix(upstreamPath, route.PathPrefix)
		if upstreamPath == "" {
			upstreamPath = "/"
		} else if !strings.HasPrefix(upstreamPath, "/") {
			upstreamPath = "/" + upstreamPath
		}
	}
	target := *base
	target.Path = strings.TrimRight(base.Path, "/") + upstreamPath
	target.RawQuery = r.URL.RawQuery

	req2 := r.Clone(r.Context())
	req2.URL = &target
	req2.RequestURI = ""
	req2.Header = make(http.Header)
	copyHeaders(req2.Header, r.Header)
	req2.Header.Set(TenantHeader, tenant.ID)
	req2.Header.Set(TraceParent, traceID)
	if req2.Host == "" {
		req2.Host = base.Host
	}

	transport := g.transport
	if transport == nil {
		transport = http.DefaultTransport
	}
	resp, err := transport.RoundTrip(req2)
	if err != nil {
		breaker.Record(false, g.now())
		status = http.StatusBadGateway
		writeErr(w, status, "upstream error")
		return
	}
	defer resp.Body.Close()
	breaker.Record(resp.StatusCode < 500, g.now())
	copyHeaders(w.Header(), resp.Header)
	status = resp.StatusCode
	w.WriteHeader(resp.StatusCode)
	_, _ = io.Copy(w, resp.Body)
}
