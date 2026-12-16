# Hints for 16-05: Capstone: Multi-Tenant Rate-Limited API Gateway & Edge Control Plane

## Level 1 — Pin the Snapshot, Then Walk the Pipeline

The hot-reload trick is to capture config **per request**: at handler entry call `cp.Acquire()` to pin the current snapshot, and release it with `defer`. `Update` builds a deep copy, validates it, checks `cfg.Version > current.Version`, and swaps an `atomic.Pointer` — readers never take a lock and never see a torn config. Everything downstream of the pin (routing, tenant lookup, limits) reads only the pinned copy, which is exactly why an in-flight request finishing on the old upstream is correct behavior, not a bug. The pipeline order matters: route+method (404/405) before auth (401) before rate limit (429) before bulkhead before breaker (503) before proxy, so cheap rejections happen before any upstream cost.

### Where counters live

Limiters, in-flight counts, breakers, and metrics are gateway state keyed by tenant/route ID — they deliberately survive config reloads (a reload must not reset everyone's token bucket). Recreate a tenant's limiter only when its rate/burst actually changed.

## Level 2 — Breaker, Bulkhead, and Histogram Details

Circuit breaker per route: count *consecutive* failures (transport error or upstream 5xx). At the threshold (3) open with `openedAt=now`; while open, reject instantly. After the cooldown, flip to half-open and admit exactly one probe (`probeInFlight=true`); probe success closes (failures reset), probe failure reopens with a fresh `openedAt`. All timestamps come from the gateway's injectable `clock` func, so tests advance time instead of sleeping. Bulkhead rejection ordering: tenant at `MaxConcurrent` → 429; priority-0 tenant while global in-flight ≥ 80% of the global cap → 503 shedding; global cap reached → 503. Histogram buckets are `[1,5,10,25,50,100,250,500,1000]ms` plus a catch-all last bucket — find the first bound greater than the latency.

## Level 3 — ServeHTTP Skeleton

```go
func (g *Gateway) ServeHTTP(w http.ResponseWriter, r *http.Request) {
    if r.URL.Path == AdminConfigPath { g.handleAdmin(w, r); return }
    lease := g.cp.Acquire()
    defer lease.Release()
    snap := lease.Snapshot()
    route := matchRoute(snap.Config.Routes, r.URL.Path)   // longest prefix
    if route == nil { writeErr(w, 404, "route not found"); return }
    if len(route.Methods) > 0 && !contains(route.Methods, r.Method) {
        w.Header().Set("Allow", strings.Join(route.Methods, ", "))
        writeErr(w, 405, "method not allowed"); return
    }
    tenant, err := g.authenticate(r, snap)
    if err != nil { writeErr(w, 401, "unauthorized"); return }
    if !g.limiterFor(tenant).Allow(g.clock()) {
        w.Header().Set("Retry-After", "1")
        g.record(route, tenant, 429); writeErr(w, 429, "rate limited"); return
    }
    release, shed := g.tryAcquire(tenant)   // bulkhead + priority shedding
    if shed { g.record(route, tenant, shed); writeErr(w, shed, "..."); return }
    defer release()
    breaker := g.breakerFor(route.ID)
    if !breaker.Allow(g.clock()) { g.record(route, tenant, 503); writeErr(w, 503, "circuit open"); return }
    // build upstream request, RoundTrip, breaker.Record(ok), copy response
    // g.record(route, tenant, status) -> metrics + access log + histogram
}
```

Pitfall: generate/adopt the trace ID *before* the proxy call so the upstream sees the same ID that lands in the access log, and record metrics on every exit path after route match — a `defer` that captures the final status is the simplest way to avoid forgetting the error branches.
