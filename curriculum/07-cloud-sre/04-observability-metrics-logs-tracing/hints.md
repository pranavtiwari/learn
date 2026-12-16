# Hints for 07-04: Observability: Metrics, Logs & Tracing

## Level 1 — Cumulative vs. Per-Bucket Storage in `Histogram`
Keep sorted upper `bounds []float64` and `buckets []uint64` of length `len(bounds) + 1` (the extra slot is `+Inf`).
In `Observe(v)`: find the first `i` where `v <= bounds[i]` (or `len(bounds)` for `+Inf`) and increment `buckets[i]` (non-cumulative internally makes `Merge` a simple element-wise sum!).
To compute **cumulative** counts for Prometheus `_bucket{le="..."}` and `Quantile(q)`, sum `buckets[0..i]` on the fly.

## Level 2 — Linear Interpolation in `Quantile(q)`
For `q in [0, 1]` and `total == 0`, return `0`.
Walk buckets `0..len(bounds)-1` maintaining `prevCount = 0` and `prevBound = 0.0`:
- `cum += buckets[i]`
- If `float64(cum) >= q*float64(total)`:
  - If `buckets[i] == 0`, return `bounds[i]`.
  - Compute `frac = (q*float64(total) - float64(prevCount)) / float64(buckets[i])`
  - Return `prevBound + frac*(bounds[i]-prevBound)`.
If the quantile lands in the `+Inf` bucket, return `bounds[len(bounds)-1]` (or `maxObserved`).

## Level 3 — Validating W3C `traceparent`
Split on `"-"` expecting 4 parts: `version` (2 hex chars `"00"`), `traceID` (32 lowercase hex chars, not all zeros), `spanID` (16 lowercase hex chars, not all zeros), `flags` (2 hex chars). Decode each hex field using `encoding/hex.DecodeString` to reject invalid characters or bad lengths cleanly!
