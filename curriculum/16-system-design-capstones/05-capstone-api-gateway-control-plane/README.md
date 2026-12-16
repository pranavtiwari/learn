# Lesson 16-05: Capstone: Multi-Tenant Rate-Limited API Gateway & Edge Control Plane

**Track:** `16-system-design-capstones` | **Difficulty:** L4 (Staff / Principal) | **Language:** Go | **Est. Time:** 120 min
**Prerequisite:** 04-04, 07-04, 06-01

> Reference: 04-04 built an L7 load balancer with health checks and a token bucket. A production edge gateway (Envoy, Kong, AWS API Gateway) adds the plane that *changes* routing live and the tenancy machinery that keeps one loud customer from starving everyone else. This capstone integrates both.

---

## 1. Why This Matters

Gateways sit in front of everything, so their failure modes are everyone's incidents. Three properties matter most. **Hot reload without drops:** routing/policy config changes must publish atomically (RCU-style): in-flight requests finish on the snapshot they started with, new requests see the new config, and a stale config push must never overwrite a newer one. **Noisy-neighbor isolation:** per-tenant token buckets cap rate, per-tenant concurrency bulkheads cap in-flight work, and under global pressure low-priority tenants shed first. **Blast-radius control:** a per-upstream circuit breaker stops hammering a dying service, while observability (per-route latency histograms, structured access logs, propagated trace headers) makes the gateway itself debuggable. This lesson builds all of it as one `http.Handler` with an admin control-plane endpoint.

---

## 2. Core Mental Model

### 2.1 RCU config snapshots

```text
PUT /__gateway/config  (X-Admin-Token) --validate--> version > current? --swap--> atomic snapshot
request start:  lease = cp.Acquire()  (pins snapshot, even across later swaps)
request end:    lease.Release()
```

`ControlPlane` holds the current `Snapshot` behind an `atomic.Pointer`. `Update` validates the whole config (unique route IDs/prefixes, parseable upstream URLs, unique tenant IDs/API keys, positive rates) and rejects non-increasing versions with `ErrStaleConfig` before swapping a deep copy in. `Snapshot()` returns a deep copy so callers can never mutate published state.

### 2.2 Request pipeline

```text
match route (longest prefix) -> method? -> authenticate -> rate limit?
  -> concurrency bulkhead? -> circuit breaker? -> proxy -> record metrics/log
        404                405           401             429            429/503              503              status|502
```

Auth accepts `X-API-Key` matching a tenant, or `Authorization: Bearer <tenant>.<expUnix>.<hexHMAC>` (HMAC-SHA256 over `tenant.exp`, constant-time compared, expiry enforced) via `IssueToken`/`VerifyToken`. Rate limiting is a per-tenant token bucket (refilled from the gateway clock, recreated if the tenant's rate/burst config changes). Bulkheads: per-tenant `MaxConcurrent` (429 when full), a global in-flight cap (503), and priority shedding — priority-0 tenants get 503 once global in-flight ≥ 80% of cap. The breaker opens after 3 consecutive upstream failures (5xx or transport error), rejects fast for a cooldown, then admits one half-open probe.

### 2.3 Observability

Every matched-route request records into per-route `RouteMetrics` (`Requests`, `Errors` = 5xx/502 outcomes, `RateLimited` = 429 outcomes, latency histogram over `[1,5,10,25,50,100,250,500,1000]ms +inf`) and a bounded (1024-entry) access log `AccessLog{RouteID, TenantID, Status, LatencyMs, TraceID}`. Trace propagation: an incoming `X-Traceparent` is forwarded upstream and logged; otherwise the gateway mints `trace-<n>` and sets it on the upstream request. Upstream requests also carry `X-Tenant-Id`. Hop-by-hop headers are stripped both ways.

**Edge cases:** admin endpoints live at `/__gateway/config` (GET returns current snapshot JSON; PUT/POST requires `X-Admin-Token` equal to the gateway secret — 401 otherwise, 400 invalid config, 409 stale version). Unknown routes 404 as JSON. All config/state access is mutex/atomic-guarded; `Metrics()` and `AccessLogs()` return copies.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 16-05
```

Open `work/16-05/` (`control.go`, `gateway.go`) and implement:

1. **Control plane** — `ValidateConfig`, `NewControlPlane`, `Update` (monotonic version, atomic publish), `Snapshot`, `Acquire`/`Release` leases.
2. **Auth** — `IssueToken`, `VerifyToken`, API-key lookup against the snapshot.
3. **Gateway** — `NewGateway(cp, secret)`, `ServeHTTP` pipeline per §2.2 (routing, auth, limiting, bulkheads, breaker, proxy), `Metrics()`, `AccessLogs()`.

Run the automated test suite:

```bash
./learn test 16-05
```

---

## 4. Further Reading

- Envoy documentation, "Configuration distribution (xDS)" — atomic config snapshots and hot-restart semantics in production gateways.
- Kong / Tyk plugin docs — per-consumer rate limiting, key auth, and priority queuing at the edge.
- Netflix Hystrix / resilience4j circuit-breaker literature — closed/open/half-open state machines used in §2.2.
- W3C Trace Context — the `traceparent` propagation this lesson simplifies to a single header.
