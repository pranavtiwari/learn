# Lesson 04-04: L7 Load Balancer & Token-Bucket Rate Limiter

**Track:** `04-networking` | **Difficulty:** L3 (Systems Engineer) | **Language:** Go | **Est. Time:** 90 min

---

## 1. Why This Matters

Every production API gateway (Envoy, NGINX, HAProxy, Cloudflare) stands between clients and backend pools performing three critical jobs at once:
1. **Protecting capacity with per-tenant rate limiting** (`429 Too Many Requests`) before noisy neighbors exhaust upstreams.
2. **Routing intelligently** away from degraded or overloaded backends using **Power-of-Two-Choices (P2C)** combined with **EWMA latency & active connections**.
3. **Cleanly proxying HTTP** (stripping RFC 7230 hop-by-hop headers and preserving `X-Forwarded-For` / `X-Forwarded-Host`).

---

## 2. Core Mental Models

### Token-Bucket Rate Limiter
Each tenant bucket holds up to `burst` tokens and refills continuously at `ratePerSec` tokens/sec:
```text
elapsed = now - lastRefill
tokens  = min(burst, tokens + elapsed * ratePerSec)
if tokens >= n: tokens -= n; return true
else: return false
```
Using an injected `clock func() time.Time` keeps time advancement 100% deterministic in tests!

### Power-of-Two-Choices (P2C) + EWMA Load Balancing
Round-robin sends traffic blindly to slow/overloaded nodes; global least-connections requires scanning every backend and suffers from herd effects.
- **P2C** picks **two** healthy backends uniformly at random (or the single healthy one if only 1 is up) and chooses whichever has the lower cost score:
  `cost = (activeConns + 1) * ewmaLatencyMs` (defaulting `ewmaLatency` cleanly until samples arrive).
- **EWMA update:** `ewma = alpha * sample + (1 - alpha) * ewma` (`alpha = 0.3`).
- **Active Health Checks (`RunHealthChecks`):** Poll each backend's `HealthCheck()`; mark healthy/unhealthy atomically, and return `503 Service Unavailable` when zero healthy backends exist.

### RFC 7230 Hop-by-Hop Headers
Strip `Connection`, `Keep-Alive`, `Proxy-Authenticate`, `Proxy-Authorization`, `Te`, `Trailer`, `Transfer-Encoding`, and `Upgrade` (plus any header named inside `Connection: ...`) when forwarding requests and copying responses!

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 04-04
```

Open `work/04-04/lb.go` and implement:
1. `NewTokenBucketLimiter(ratePerSec, burst float64, clock func() time.Time) *TokenBucketLimiter`, `Allow(tenant string) bool`, `AllowN(tenant string, n float64) bool`.
2. `NewLoadBalancer(backends []BackendConfig, limiter *TokenBucketLimiter, rng *rand.Rand) *LoadBalancer`.
3. `(lb *LoadBalancer) RunHealthChecks()` — evaluate all backend `HealthCheck` callbacks.
4. `(lb *LoadBalancer) ServeHTTP(w http.ResponseWriter, r *http.Request)` — rate-limit by `X-Tenant-ID` (or `r.RemoteAddr`), select healthy backend via P2C, strip hop-by-hop headers, append `X-Forwarded-For` / set `X-Forwarded-Host`, forward via backend `Transport`, update activeConns & EWMA latency, and write status/headers/body.

Run the automated test suite:
```bash
./learn test 04-04
```

---

## 4. Further Reading
- Mitzenmacher, *The Power of Two Choices in Randomized Load Balancing* (IEEE TPDS, 2001)
- Linkerd / Envoy Documentation: *Peak EWMA Load Balancing*
