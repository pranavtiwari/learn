package gateway

import (
	"errors"
	"net/http"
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

type circuitBreaker struct {
	mu            sync.Mutex
	failures      int
	open          bool
	halfOpen      bool
	probeInFlight bool
	openedAt      time.Time
	threshold     int
	cooldown      time.Duration
}

// Gateway is the data-plane HTTP handler plus the admin endpoint.
type Gateway struct {
	cp               *ControlPlane
	secret           string
	transport        http.RoundTripper
	clock            func() time.Time
	failureThreshold int
	cooldown         time.Duration
	globalLimit      int

	limitersMu      sync.Mutex
	limiters        map[string]*tenantLimiter
	concMu          sync.Mutex
	tenantInflight  map[string]int
	globalInflight  int
	breakersMu      sync.Mutex
	breakers        map[string]*circuitBreaker
	metricsMu       sync.Mutex
	metrics         map[string]*RouteMetrics
	logs            []AccessLog
	traceCounter    atomic.Uint64
}

func NewGateway(cp *ControlPlane, secret string) *Gateway {
	return &Gateway{cp: cp, secret: secret, transport: http.DefaultTransport, clock: time.Now, failureThreshold: 3, cooldown: 30 * time.Second, globalLimit: 256, limiters: map[string]*tenantLimiter{}, tenantInflight: map[string]int{}, breakers: map[string]*circuitBreaker{}, metrics: map[string]*RouteMetrics{}}
}

// SetClock overrides the clock used for rate limiting, breaker cooldowns, and token checks.
func (g *Gateway) SetClock(fn func() time.Time) {
	if fn != nil {
		g.clock = fn
	}
}

// SetGlobalLimit sets the global in-flight concurrency cap used for bulkhead shedding.
func (g *Gateway) SetGlobalLimit(limit int) {
	g.concMu.Lock()
	defer g.concMu.Unlock()
	g.globalLimit = limit
}

var _ = errors.New

func (g *Gateway) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	w.WriteHeader(http.StatusNotImplemented)
}

func (g *Gateway) Metrics() map[string]RouteMetrics {
	return nil
}

func (g *Gateway) AccessLogs() []AccessLog {
	return nil
}
