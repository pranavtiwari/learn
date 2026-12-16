# Lesson 04-04: L7 Load Balancer & Token-Bucket Rate Limiter

**Track:** `04-networking` | **Difficulty:** L3 (Systems Engineer) | **Language:** Go | **Est. Time:** 90 min

---

## 1. Why This Matters

Every production Layer-7 API gateway—Envoy, NGINX, HAProxy, Cloudflare—sits on the critical path between external clients and backend service pools. If it passes traffic through blindly, two failure modes rapidly bring down the fleet: a single misbehaving tenant floods shared upstreams until every customer sees timeouts, or a degraded backend with high latency attracts the same share of traffic as healthy nodes and causes cascading queue buildup.

Solving both requires three coordinated mechanisms at L7: **per-tenant rate limiting** to shed excess load at the edge (`429 Too Many Requests`), **adaptive load balancing** that steers away from slow or congested nodes using real-time latency and concurrency signals, and **strict HTTP proxy hygiene** so connection-scoped headers and client identity metadata survive multi-hop routing cleanly.

Building a reverse proxy from first principles in Go shows how these three layers interact under concurrency. Rather than treating rate limiting and load balancing as magic middleware flags, you will implement the exact math behind token buckets, Power-of-Two-Choices (P2C) selection with Peak EWMA decay, and RFC 7230 hop-by-hop header stripping.

---

## 2. Core Mental Model

### 2.1 Per-Tenant Token-Bucket Rate Limiter

A token bucket allows controlled short bursts while enforcing a long-term average rate `ratePerSec` per tenant. Each tenant key (`X-Tenant-ID`, falling back to client IP when absent) owns an independent bucket initialized at full capacity `burst`:

```text
         refill: elapsed * ratePerSec (capped at burst)
                          │
                          ▼
   ┌────────────────────────────────┐
   │  [ * * * * * . . . ]  cap=burst│ ──► AllowN(n): if tokens >= n
   └────────────────────────────────┘        consume n -> true (200)
                                             else       -> false (429)
```

Instead of running a background ticker goroutine per tenant (which leaks memory and wakes up needlessly), compute refills **lazily** on each `Allow` / `AllowN` call using an injected `clock func() time.Time`:

```text
elapsed = now.Sub(last).Seconds()
if elapsed > 0:
    tokens = min(burst, tokens + elapsed * ratePerSec)
    last   = now
if tokens + 1e-9 >= n:
    tokens -= n
    return true
return false
```

The small `1e-9` epsilon prevents IEEE-754 floating-point rounding (e.g., `0.4 * 5.0` or `0.2 + 0.4`) from falsely rejecting an exact boundary call. Injecting `clock` makes unit tests 100% deterministic without `time.Sleep`.

### 2.2 Power-of-Two-Choices (P2C) + Decaying EWMA Load Balancing

Why not Round-Robin or Global Least-Connections?
- **Round-Robin** ignores backend health and speed: a node suffering GC pauses or CPU throttling keeps receiving $1/N$ of requests, inflating fleet tail latency.
- **Global Least-Connections** requires inspecting every node on every request and creates **herd effects**: when a new node joins or recovers with `active == 0`, every proxy worker piles onto it simultaneously.

**Power-of-Two-Choices (P2C)** resolves both problems in $O(1)$ time:

```text
Healthy backends: [b0, b1, b2, b3, b4]
  1. Sample two distinct healthy nodes uniformly at random: (b1, b3)
  2. Score each: cost = (activeConns + 1) * decayedEWMA(now)
  3. Pick min(cost(b1), cost(b3))
```

Mitzenmacher's classic theorem proves that picking the best of just **two** random choices reduces maximum queue depth from $\Theta(\log N / \log \log N)$ to $\Theta(\log \log N)$—exponentially better than random without global coordination or herding.

Each backend maintains an **Exponentially Weighted Moving Average (EWMA)** of observed latency (`alpha = 0.3`):

```text
ewma = alpha * sampleMs + (1 - alpha) * decayedPrevMs
```

Two practical details make EWMA safe in production:
1. **Time decay:** If a backend hits a transient error (penalized with a high latency sample such as `50 ms`) and receives zero traffic afterward, its EWMA would stay frozen forever, permanently starving it even after recovery. Decaying idle EWMA exponentially with time (`ewma * exp(-elapsed / tau)`) lets the node naturally re-enter rotation after cooling down.
2. **Baseline floor:** Clamping decayed EWMA to a small positive floor (e.g., `0.1 ms`) keeps `cost = (activeConns + 1) * ewma` positive so `activeConns` always breaks ties even for ultra-fast responses.

### 2.3 L7 HTTP Proxying & RFC 7230 Hop-by-Hop Headers

An L7 proxy terminates the client's HTTP request and opens (or reuses) a separate upstream transport connection. Mixing connection-level headers across those two hops causes subtle protocol corruption (such as `Transfer-Encoding` mismatches or leaking internal `Proxy-Authorization`).

| Proxy Step | Rule | Reason |
|---|---|---|
| Strip request & response hop-by-hop headers | Remove `Connection`, `Keep-Alive`, `Proxy-Authenticate`, `Proxy-Authorization`, `Te`, `Trailer`, `Transfer-Encoding`, `Upgrade`, plus any field names listed inside `Connection: ...` | Those headers apply only to a single transport link (RFC 7230 §6.1), never end-to-end |
| Path prefix joining | Join `backend.URL.Path` and `r.URL.Path` cleanly with a single `/` | Supports backends mounted under subpaths like `http://b1.internal/v1` |
| `X-Forwarded-Host` | Set to `r.Host` if not already present | Lets backends reconstruct the external hostname |
| `X-Forwarded-For` | Append client IP (stripped of port via `net.SplitHostPort`) to any existing `X-Forwarded-For` chain | Preserves full client-to-proxy IP audit trail |

### 2.4 Trade-offs: Active vs. Passive Health Checks

- **Active health checks (`RunHealthChecks`):** Poll each backend's `HealthCheck` callback out-of-band and update an atomic `healthy` flag. Detects dead processes before live user requests hit them, and returns `503 Service Unavailable` immediately when zero healthy backends remain.
- **Passive feedback (EWMA penalty):** On an upstream `RoundTrip` error, record a high latency penalty (`50 ms`) and return `502 Bad Gateway`. This steers subsequent traffic away within milliseconds without waiting for the next health-check interval, while time-decay prevents permanent blackholing.

### 2.5 Failure Modes & Edge Cases

- **Negative or `NaN` token requests:** `AllowN(tenant, n)` must return `false` for `n < 0` or `math.IsNaN(n)` without mutating the bucket.
- **Zero healthy backends:** `pickBackend` returns `nil`, and `ServeHTTP` must fail fast with `503 Service Unavailable` instead of panicking or dialing a dead node.
- **Single healthy backend:** When `len(healthy) == 1`, P2C cannot pick two distinct indices—return `healthy[0]` directly without calling `rng.Intn(0)`.
- **Concurrent safety:** `TokenBucketLimiter` buckets and `rand.Rand` (not goroutine-safe in Go's `math/rand`) must be mutex-protected; `active` counters and `healthy` flags must use atomics (`atomic.Int64`, `atomic.Bool`). Always decrement `active` via `defer` so upstream errors never leak active counts.
- **Multi-value `Connection` and `X-Forwarded-For` headers:** Clients can send multiple `Connection` header lines or comma-separated tokens (`Connection: X-Hop-Secret, X-Other-Hop`). Parse every value before deleting `Connection` itself.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 04-04
```

Open `work/04-04/lb.go` and implement:

1. **`NewTokenBucketLimiter(ratePerSec, burst float64, clock func() time.Time) *TokenBucketLimiter`** — defaults nil `clock` to `time.Now`; tracks per-tenant buckets initialized to `burst`.
2. **`Allow(tenant string) bool`** and **`AllowN(tenant string, n float64) bool`** — lazy elapsed-time refill, rejects invalid/negative `n`, atomically checks and deducts tokens under lock.
3. **`NewLoadBalancer(backends []BackendConfig, limiter *TokenBucketLimiter, rng *rand.Rand) *LoadBalancer`** — parses each `BackendConfig.URL`, defaults nil `Transport` to `http.DefaultTransport` and nil `rng` to a seeded `*rand.Rand`, and initializes backends as healthy.
4. **`(lb *LoadBalancer) RunHealthChecks()`** — evaluates each non-nil `HealthCheck()` and updates the backend's atomic health state.
5. **`(lb *LoadBalancer) ServeHTTP(w http.ResponseWriter, r *http.Request)`**:
   - Rate-limit by `X-Tenant-ID` header (falling back to client host from `r.RemoteAddr`), returning `429` if rejected.
   - Select a healthy backend via P2C + decayed EWMA cost (`503` if none healthy).
   - Clone request, rewrite scheme/host/path prefix, strip hop-by-hop headers, set `X-Forwarded-Host` and append `X-Forwarded-For`.
   - Track `active` in-flight requests, invoke `Transport.RoundTrip`, record latency (or `50 ms` penalty and `502` on error), strip response hop-by-hop headers, and copy status, headers, and body to `w`.

Run the automated test suite:
```bash
./learn test 04-04
```

---

## 4. Further Reading

- Michael Mitzenmacher, *The Power of Two Choices in Randomized Load Balancing* (IEEE TPDS, 2001) — the mathematical proof behind P2C queue reduction.
- Linkerd & Envoy Architecture Docs, *Peak EWMA Load Balancing* — applying time-decayed EWMA + active requests in production service meshes.
- RFC 7230 §6.1 / RFC 9110 §7.6.1 — hop-by-hop vs. end-to-end header semantics.
- [Paper Distillation: *The Tail at Scale*](../../../papers/the-tail-at-scale.md) — why avoiding slow outliers dominates fleet p99 latency.
