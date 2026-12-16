package lb

import (
	"math/rand"
	"net/http"
	"time"
)

// TokenBucketLimiter enforces per-tenant token-bucket rate limits.
type TokenBucketLimiter struct{}

// NewTokenBucketLimiter constructs a limiter refilling at ratePerSec up to burst tokens.
func NewTokenBucketLimiter(ratePerSec, burst float64, clock func() time.Time) *TokenBucketLimiter {
	return &TokenBucketLimiter{}
}

// Allow checks and consumes 1 token for tenant.
func (l *TokenBucketLimiter) Allow(tenant string) bool {
	return false
}

// AllowN checks and consumes n tokens for tenant.
func (l *TokenBucketLimiter) AllowN(tenant string, n float64) bool {
	return false
}

// BackendConfig defines an upstream backend server.
type BackendConfig struct {
	ID          string
	URL         string
	Transport   http.RoundTripper
	HealthCheck func() bool
}

// LoadBalancer is an L7 reverse proxy with P2C load balancing and rate limiting.
type LoadBalancer struct{}

// NewLoadBalancer initializes a LoadBalancer over backends.
func NewLoadBalancer(backends []BackendConfig, limiter *TokenBucketLimiter, rng *rand.Rand) *LoadBalancer {
	return &LoadBalancer{}
}

// RunHealthChecks executes HealthCheck callbacks for all backends and updates health state.
func (lb *LoadBalancer) RunHealthChecks() {}

// ServeHTTP rate-limits, selects a healthy backend via P2C, and proxies the request.
func (lb *LoadBalancer) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	http.Error(w, "TODO: not implemented", http.StatusNotImplemented)
}
