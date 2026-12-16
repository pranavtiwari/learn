# Hints for 04-04: L7 Load Balancer & Token-Bucket Rate Limiter

## Level 1 — Token Bucket State per Tenant
Store `map[string]*bucket` guarded by a `sync.Mutex`, where `bucket{tokens float64, last time.Time}`.
On first request for a tenant, initialize `tokens = burst` and `last = now` before deducting `n`.
If `clock == nil`, default to `time.Now`.

## Level 2 — Cloning Requests & Hop-by-Hop Header Stripping
Never mutate the incoming `*http.Request` directly:
```go
outReq := r.Clone(r.Context())
targetURL, _ := url.Parse(backend.URL)
outReq.URL.Scheme = targetURL.Scheme
outReq.URL.Host = targetURL.Host
outReq.RequestURI = "" // http.RoundTripper requires empty RequestURI
```
Check `r.Header.Get("Connection")` for custom comma-separated hop-by-hop header names to strip alongside the 8 standard RFC 7230 headers.

## Level 3 — P2C Selection & Avoiding Zero-EWMA Bias
If a backend has never served a request yet (`ewma == 0`), use a small seed (e.g., `1ms`) or compare `activeConns` first and then `ewma` (`score = float64(active+1) * max(ewmaMs, 0.1)`).
When a backend returns a transport error or `5xx`, you may also update its EWMA high or mark passive failure if needed—while keeping `RunHealthChecks()` authoritative for recovery!
Remember `defer backend.decActive()` so panics/errors never leak active connection counts.
