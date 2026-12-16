# Lesson 07-04: Observability: Metrics, Structured Logs & Tracing

**Track:** `07-cloud-sre` | **Difficulty:** L3 (Systems Engineer) | **Language:** Go | **Est. Time:** 75 min

> Reference: Pair this lesson with [Observability Stack Guide](../../../guides/observability-stack.md).
>
> *Scope note:* While the paired guide covers structured logging alongside metrics and tracing, the hands-on exercise in this unit focuses on **metrics (counters, mergeable histograms, Prometheus exposition), W3C Trace Context & span trees, and multi-window SLO burn-rate alerting**.

---

## 1. Why This Matters

Averages conceal outages: if 99% of API requests finish in `5 ms` and 1% stall for `10,000 ms`, the mean (`105 ms`) looks unremarkable while 1 in 100 users hits client timeouts. Understanding that tail requires quantiles (`p95`, `p99`), yet computing fleet-wide quantiles across 50 autoscaled pods breaks down if every pod merely exports a pre-computed `p99`—you cannot average percentiles across machines. You need **mergeable histograms** whose bucket counts sum cleanly across nodes.

Metrics alone only tell you *that* latency spiked; finding *which* downstream RPC caused it across a fan-out of microservices requires **distributed tracing** via standardized **W3C Trace Context** propagation (`traceparent`). Finally, turning telemetry into actionable pages without waking on-call engineers for every 10-second network blip requires **multi-window SLO burn-rate alerting**, where alerts fire only when both short and long windows confirm an active, budget-threatening outage.

Implementing these three observability primitives from scratch in Go reveals the exact mathematics, lock-safety invariants, and wire parsing rules powering Prometheus, OpenTelemetry, and Google's SRE alerting framework.

---

## 2. Core Mental Model

### 2.1 Counters & Mergeable Bucket Histograms

A **`Counter`** is a thread-safe, monotonically non-decreasing `float64` metric (`Add` ignores negative deltas and `NaN`). A **`Histogram`** partitions observations into sorted upper bounds `bounds` plus an implicit `+Inf` overflow bucket (`len(buckets) == len(bounds) + 1`), alongside total `count` and `sum`:

```text
bounds = [10, 50, 100]   ->   buckets: [<=10, (10,50], (50,100], >100 (+Inf)]
Observe(5), Observe(20), Observe(150):
  buckets = [1, 1, 0, 1],  count = 3,  sum = 175
```

Because each pod uses identical bucket boundaries, merging two histograms (`h1.Merge(h2)`) simply adds `buckets[i]`, `count`, and `sum` element-wise—exact, associative, and commutative.

To estimate **`Quantile(q)`** (`0 < q <= 1`) from bucket counts, find the first bounded bucket whose cumulative count reaches `target = q * count`, then linearly interpolate across `[prevBound, upperBound]`:

```text
rank = q * totalCount
frac = (rank - prevCount) / bucketCount
est  = prevBound + frac * (upperBound - prevBound)
```

If `q` falls in the `+Inf` overflow bucket, clamp cleanly to `bounds[len(bounds)-1]`.

### 2.2 Registry Collision Safety & Prometheus Exposition

A **`Registry`** interns metrics by `(name, labels)` so repeated calls to `reg.Counter("http_requests_total", labels)` return the same pointer. Two subtleties matter in production:
1. **Unambiguous map keys:** Simply joining `k=v` with commas lets `{"a": "1,b=\"2\""}` collide with `{"a": "1", "b": "2"}`. Length-prefixing every name, key, and value (`len:str`) guarantees zero key collisions.
2. **Prometheus text format & escaping:** Sort label keys lexicographically, escape `\`, `"`, and `\n` in label values (`promLabelEscaper`), and emit cumulative bucket counts (`le="..."` and `le="+Inf"`), `_sum`, and `_count` for every histogram:

```text
http_requests_total{service="api",status="200"} 5
http_latency_ms_bucket{service="api",le="10"} 150
http_latency_ms_bucket{service="api",le="50"} 190
http_latency_ms_bucket{service="api",le="+Inf"} 200
http_latency_ms_sum{service="api"} 2450
http_latency_ms_count{service="api"} 200
```

### 2.3 W3C `traceparent` Context & Span Trees

Every cross-service hop carries a single ASCII header linking spans across process boundaries:

```text
00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01
│  └──────────────┬───────────────┘ └───────┬──────┘ └┬┘
│           32-char lowercase hex     16-char hex     flags (bit 0 = Sampled)
version     TraceID (16B, non-zero)   SpanID (8B)
```

When a service receives a `traceparent` header:
- `ParseTraceparent` strictly validates version `"00"`, exact lengths (`32` and `16` and `2`), **lowercase** hex characters only, and rejects all-zero `TraceID` or `SpanID`.
- `StartSpan(name, parent)` inherits `parent.TraceID`, sets `ParentSpanID = parent.SpanID`, and generates a fresh non-zero 8-byte `SpanID` (or generates a new 16-byte `TraceID` with empty `ParentSpanID` when `parent == nil`).
- `TraceTree(traceID)` returns cloned spans sorted chronologically by `StartTime`.

### 2.4 Multi-Window SLO Burn-Rate Alerting

Given `sloTarget` (e.g., `0.999` for 99.9% availability), the **error budget** is `budget = 1.0 - sloTarget = 0.001`. A **burn rate** of `14.4x` means the service is consuming its entire 30-day error budget in `30d / 14.4 = 50 hours` (`errRate >= 14.4 * 0.001 = 0.0144`).

Why require **both** a short window (e.g., 5 min) and a long window (e.g., 1 hr) to exceed `burnThreshold * budget`?
- **Short window only:** Flaps on brief 30-second blips.
- **Long window only:** Keeps paging for 45 minutes *after* the incident is already mitigated.
- **Both `shortErrRate >= threshold` AND `longErrRate >= threshold`:** Fires only when the burn is both sustained enough to matter and *still happening right now*.

### 2.5 Failure Modes & Edge Cases

- **Deadlock in `Histogram.Merge`:** Never hold locks on two histograms simultaneously in arbitrary order—`h1.Merge(h2)` concurrently with `h2.Merge(h1)` will AB-BA deadlock! Snapshot `other` under `other.mu`, release `other.mu`, then lock `h.mu` to validate `bounds` equality and add buckets. Handle `other == nil` and `h == other` safely as no-ops.
- **IEEE-754 float boundary on burn rate:** `1.0 - 0.999` in binary floating point is `0.0010000000000000009`, so `14.4 * (1.0 - 0.999)` slightly exceeds `0.0144`! Adding a tiny `1e-12` epsilon (`rate + 1e-12 >= burnThreshold * budget`) ensures exact boundary tests pass.
- **Concurrent `Tracer` ID generation:** `math/rand.Rand` is not goroutine-safe; guard `rng.Read` and the span map under `Tracer.mu`, and return defensive clones in `TraceTree` so callers cannot race on `Span.Attrs`.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 07-04
```

Open `work/07-04/obs.go` and implement:

1. **`Counter`** (`Inc()`, `Add(delta float64)`, `Value() float64`) — thread-safe monotonic counter ignoring negative or `NaN` deltas.
2. **`Histogram`** (`NewHistogram(bounds []float64)`, `Observe(v float64)`, `Count() uint64`, `Sum() float64`, `Quantile(q float64) float64`, `Merge(other *Histogram) error`) — sorted unique bounds, linear quantile interpolation, deadlock-free merge rejecting mismatched bounds.
3. **`Registry`** (`NewRegistry()`, `Counter(name, labels)`, `Histogram(name, labels, bounds)`, `ExposePrometheus() string`) — collision-free metric interning and sorted, label-escaped Prometheus exposition (emitting cumulative `_bucket` lines, `_sum`, and `_count`).
4. **W3C Trace Context & `Tracer`**:
   - `FormatTraceparent(tc TraceContext) string` & `ParseTraceparent(header string) (TraceContext, error)` — strict `"00"` lowercase-hex non-zero validation.
   - `NewTracer(rng *rand.Rand)`, `StartSpan(name string, parent *TraceContext) *Span`, `FinishSpan(s *Span)`, `TraceTree(traceID string) []*Span` — thread-safe span creation, timestamping, and time-ordered trace reconstruction.
5. **`EvaluateBurnRate(sloTarget, shortErrRate, longErrRate, burnThreshold float64) bool`** — fires only when `budget > 0`, `burnThreshold > 0`, and both windows meet or exceed `burnThreshold * (1 - sloTarget)` (with float epsilon).

Run the automated test suite:
```bash
./learn test 07-04
```

---

## 4. Further Reading

- Betsy Beyer et al., *The Site Reliability Workbook*, Chapter 5 ("Alerting on SLOs") — derivation of multi-window, multi-burn-rate alerting rules.
- W3C Recommendation: *Trace Context* (`traceparent` header specification).
- Prometheus Documentation: *Histograms and Summaries* & *Exposition Formats*.
- [Paper Distillation: *The Tail at Scale*](../../../papers/the-tail-at-scale.md) — why p99 tail behavior drives distributed system observability.
