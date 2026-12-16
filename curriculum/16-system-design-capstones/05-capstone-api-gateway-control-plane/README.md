# Lesson 16-05: Capstone: Multi-Tenant Rate-Limited API Gateway & Edge Control Plane

**Track:** `16-system-design-capstones` | **Difficulty:** L4 (Staff / Principal) | **Language:** Go | **Est. Time:** 120 min
**Prerequisite:** 04-04, 07-04, 06-01

> Reference: 04-04 built an L7 load balancer with health checks and a token bucket. A production edge gateway (Envoy, Kong, AWS API Gateway) adds the plane that *changes* routing live and the tenancy machinery that keeps one loud customer from starving everyone else. This capstone integrates both.

---

## 1. Why This Matters

API gateways sit in front of every backend service, so a bug or saturation event at the edge becomes an outage for the entire platform. Running a multi-tenant gateway in production requires solving three coupled problems simultaneously: **zero-downtime hot reloads**, **noisy-neighbor isolation**, and **upstream blast-radius containment**.

First, routing and tenant quota updates cannot restart the process or hold a global lock while slow upstream requests finish; the control plane must publish immutable snapshots atomically (RCU-style) so in-flight requests pin the snapshot they started with while new requests immediately pick up the new revision—and stale config pushes never roll back newer state. Second, a single abusive tenant must be stopped at the edge via **per-tenant rate limits** and **concurrency bulkheads**, while global overload sheds low-priority traffic first instead of letting every customer time out together. Third, when an upstream starts failing, a per-upstream **circuit breaker** must trip fast rather than piling retries onto a dying service, backed by per-route latency histograms, bounded access logs, and distributed trace IDs so operators can diagnose incidents in seconds.

This capstone combines all of those moving parts—`ControlPlane`, HMAC-SHA256 bearer auth, token buckets, priority bulkheads, circuit breakers, reverse proxying, and observability—into one `http.Handler` testable end to end.

---

## 2. Core Mental Model

### RCU Control Plane & Snapshot Leases

```text
PUT /__gateway/config (X-Admin-Token)
   │
   ▼
ValidateConfig(cfg) ──► cfg.Version > cur.Version? ──► atomic.Pointer[Snapshot].Store(&snap)
                                    │
                                    └── No -> 409 Conflict (ErrStaleConfig)

Data-Plane Request:
   lease := cp.Acquire()      // atomic load + activeLeases.Add(1)
   defer lease.Release()      // activeLeases.Add(-1) once (idempotent via atomic.Bool)
   snap := lease.Snapshot()   // pinned for entire request, unaffected by concurrent Update()
```

`ControlPlane` separates **configuration mutation** from **data-plane reads** using Read-Copy-Update (RCU) semantics:
- `ValidateConfig` rejects invalid configurations before anything swaps: non-empty unique `Route.ID`s and `PathPrefix`es (starting with `/`), valid HTTP/HTTPS `Upstream` URLs, non-empty unique `Tenant.ID`s and `APIKey`s, and positive `RatePerSec` / `Burst`.
- `Update(cfg)` validates `cfg`, enforces strictly increasing `cfg.Version > current.Version` (else `ErrStaleConfig`), deep-copies routes and tenants so callers cannot mutate published slices later, and atomically swaps the `atomic.Pointer[Snapshot]`.
- `Acquire()` / `Release()` pin a snapshot for the lifetime of an HTTP request and track `ActiveLeases()` so callers/tests can verify zero-drop drain behavior across live reloads.

### Data-Plane Request Pipeline & Status Codes

```text
Incoming HTTP Request
  ├─ path == "/__gateway/config" ──► Admin Handler (GET=200 JSON, PUT/POST requires X-Admin-Token -> 401/400/409/200)
  └─ data plane:
       [1] Route Match (longest PathPrefix) ──(none)──► 404 JSON
       [2] Method Check (if Methods non-empty) ─(bad)──► 405 Method Not Allowed
       [3] Auth: X-Api-Key OR Bearer <tenant>.<exp>.<hexHMAC> ──► 401 Unauthorized
       [4] Per-Tenant Token Bucket ──(empty)──► 429 Too Many Requests (RateLimited++)
       [5] Bulkhead: tenantInflight >= MaxConcurrent -> 429
                     globalInflight >= globalLimit (or >= 80% when Priority == 0) -> 503
       [6] Upstream Circuit Breaker (open -> 503; half-open allows 1 probe)
       [7] Reverse Proxy (strip prefix if set, strip hop-by-hop headers, set X-Tenant-Id & X-Traceparent)
             ──(transport error)──► 502 Bad Gateway (counts as breaker failure)
             ──(5xx from upstream)──► counts as breaker failure; 2xx–4xx resets breaker
       [8] Record RouteMetrics (Requests, Errors on 5xx/502, Latency histogram) & AccessLog (cap 1024)
```

### Auth, Rate Limiting, Bulkheads & Circuit Breaker Details

- **HMAC Bearer Tokens (`IssueToken` / `VerifyToken`):** Format is `<tenantID>.<expUnix>.<hexHMAC>` where the MAC is `HMAC-SHA256(secret, "<tenantID>.<expUnix>")`. `VerifyToken` checks structure, verifies the MAC with `hmac.Equal` (constant-time), and rejects `now.Unix() > expUnix` (using the gateway's injectable `clock` during requests).
- **Dynamic Token Bucket Reconfiguration:** Each tenant's `tenantLimiter` refills at `rate * elapsed` tokens capped at `burst` using `g.clock()`. If a control-plane `Update` changes a tenant's `RatePerSec` or `Burst`, the gateway refreshes/recreates that limiter to honor the new quota immediately without losing existing tenants' state.
- **Priority Bulkhead Shedding:** When `globalLimit > 0`: any request exceeding `globalInflight >= globalLimit` receives `503`. When `tenant.Priority == 0` and `globalInflight >= 0.8 * globalLimit` (e.g., `globalInflight * 10 >= globalLimit * 8`), low-priority traffic is shed with `503` while higher-priority tenants (`Priority > 0`) retain the remaining 20% headroom. Always decrement `tenantInflight` and `globalInflight` in `defer` after admission!
- **Circuit Breaker:** Tracks consecutive upstream failures (transport errors or `5xx` responses) per upstream URL. After `failureThreshold` (default `3`) consecutive failures, the breaker opens for `cooldown` (`30s` by default), failing fast with `503`. Once `cooldown` elapses (`g.clock()`), the breaker enters `halfOpen` and admits **one** probe (`probeInFlight`): a non-5xx response closes and resets it; a failure re-opens it for another `cooldown`.

### Observability & Header Hygiene

Every matched route request updates `RouteMetrics` (`Requests`, `Errors` for `5xx`/`502`, `RateLimited` for `429`, and cumulative/bucketed latency histogram over `HistogramBoundsMs = [1, 5, 10, 25, 50, 100, 250, 500, 1000]` + `+inf`) and appends an `AccessLog{RouteID, TenantID, Status, LatencyMs, TraceID}` capped at the latest `1024` entries. Incoming `X-Traceparent` is preserved and forwarded; if missing, the gateway generates `trace-<n>` via `traceCounter`. Standard hop-by-hop headers (`Connection`, `Keep-Alive`, `Proxy-Authenticate`, `Proxy-Authorization`, `TE`, `Trailer`, `Transfer-Encoding`, `Upgrade`) are stripped on both request and response.

### Failure Modes & Edge Cases

- **Longest-prefix route matching:** If routes exist for `/api` and `/api/v2`, a request to `/api/v2/users` must match `/api/v2` regardless of slice order; also avoid matching `/api` against `/apiv2` unless prefix semantics match boundary rules cleanly.
- **Double `ConfigLease.Release()`:** `Release()` must use `released.CompareAndSwap(false, true)` so calling `Release()` twice never underflows `activeLeases`.
- **Stale vs. concurrent `ControlPlane.Update`:** Guard `Update` (e.g. with a mutex alongside the `atomic.Pointer`) so two concurrent `Update` calls cannot both pass the version check and let the lower version overwrite the higher one.
- **Half-open probe race:** While a single half-open probe is in flight (`probeInFlight == true`), concurrent requests to that same upstream must be rejected (`503`) rather than allowing a stampede of simultaneous probes.
- **Snapshot & metrics isolation:** `ControlPlane.Snapshot()`, `Gateway.Metrics()`, and `Gateway.AccessLogs()` must return deep copies so external callers cannot race with or mutate internal gateway state.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 16-05
```

Open `work/16-05/` (package `gateway`) and implement both files:

1. **`control.go` (`ControlPlane` & Auth)**:
   - `ValidateConfig(cfg Config) error` — validates unique route IDs/prefixes, valid upstream URLs, unique tenant IDs/API keys, and positive `RatePerSec`/`Burst`.
   - `NewControlPlane(cfg Config) (*ControlPlane, error)`, `Update(cfg Config) (Snapshot, error)` (monotonic `Version`, else `ErrStaleConfig`), `Snapshot() Snapshot`.
   - `Acquire() *ConfigLease`, `ActiveLeases() int64`, `(*ConfigLease).Snapshot() Snapshot`, `(*ConfigLease).Release()`.
   - `IssueToken(secret, tenantID string, expiresAt time.Time) string` and `VerifyToken(secret, token string, now time.Time) (string, error)` (HMAC-SHA256 + expiry check).
2. **`gateway.go` (`Gateway`)**:
   - `ServeHTTP(w http.ResponseWriter, r *http.Request)` — admin endpoint `/__gateway/config` (`GET` snapshot; `PUT`/`POST` authenticated by `X-Admin-Token`, returning `401`/`400`/`409`/`200`) and full data-plane pipeline (longest-prefix match, method check, API-key/Bearer auth, token bucket, per-tenant & priority global bulkheads, circuit breaker, prefix-stripping reverse proxy, trace & tenant header propagation, hop-by-hop stripping).
   - `Metrics() map[string]RouteMetrics` and `AccessLogs() []AccessLog` — defensive copies of per-route counters/latency histograms and bounded 1024-entry access logs.

Run the automated test suite:

```bash
./learn test 16-05
```

---

## 4. Further Reading

- Envoy Proxy Documentation, *Configuration Distribution (xDS)* — atomic snapshot swaps and drain semantics in production edge proxies.
- [Observability Stack Guide](../../../guides/observability-stack.md) — histograms, structured logs, and trace-context propagation.
- Jeffrey Dean & Luiz André Barroso, *The Tail at Scale* (CACM 2013) — [papers/the-tail-at-scale.md](../../../papers/the-tail-at-scale.md)
- Bellare, Canetti & Krawczyk, *Keying Hash Functions for Message Authentication (HMAC)* — [papers/hmac.md](../../../papers/hmac.md)
- W3C Trace Context Specification & Netflix Hystrix / resilience4j circuit-breaker pattern.
