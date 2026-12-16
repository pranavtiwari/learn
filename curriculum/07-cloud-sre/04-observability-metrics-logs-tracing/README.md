# Lesson 07-04: Observability: Metrics, Structured Logs & Tracing

**Track:** `07-cloud-sre` | **Difficulty:** L3 (Systems Engineer) | **Language:** Go | **Est. Time:** 75 min

> Reference: Pair this lesson with [Observability Stack Guide](../../../guides/observability-stack.md).
>
> *Scope note:* While the paired guide covers structured logging alongside metrics and tracing, the hands-on exercise in this unit focuses on **metrics (counters, mergeable histograms, Prometheus exposition), W3C Trace Context & span trees, and multi-window SLO burn-rate alerting**.

---

## 1. Why This Matters

Averages lie: if 99% of requests take `5 ms` and 1% take `10,000 ms`, the average looks fine while your customers experience timeouts. Meanwhile, aggregating percentiles across 50 servers requires **mergeable histograms**, debugging cross-service latency requires **W3C Trace Context propagation**, and paging without burnout requires **multi-window SLO burn-rate alerts**.

---

## 2. Core Mental Models

### 1. Mergeable Bucket Histograms (Why You Never Average Percentiles!)
You cannot average `p99` from Server A and Server B. Instead, each server records observations into identical **cumulative buckets** (`le = 5, 10, 25, 50, 100, +Inf`) plus `count` and `sum`.
- **Merging across pods:** Simply add bucket counts element-wise!
- **Quantile estimation (`Quantile(q)`):** Find the first bucket whose cumulative count $\ge q \cdot N$, then linearly interpolate between `[prevBound, upperBound]`:
  ```text
  rank = q * totalCount
  frac = (rank - prevCount) / (bucketCount - prevCount)
  est  = prevBound + frac * (upperBound - prevBound)
  ```

### 2. W3C `traceparent` Header Format
```text
00-<32-hex-trace-id>-<16-hex-span-id>-<2-hex-flags>
```
Example: `00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01`
- Every downstream RPC parses the incoming `traceparent`, keeps the **same `TraceID`**, records `ParentSpanID = incoming.SpanID`, generates a fresh 8-byte `SpanID`, and propagates the new header forward!

### 3. Multi-Window SLO Burn-Rate Alerting (Google SRE Workbook)
Given `sloTarget` (e.g., `0.999` → error budget `1 - 0.999 = 0.001`), the **burn rate** of an observed error rate `errRate` is `errRate / errorBudget`.
- **Single-window alerts flap** on tiny blips or keep firing long after recovery.
- **Multi-window alerts** fire **only** when **both** the short window (e.g., 5 min) AND long window (e.g., 1 hr) meet or exceed `burnThreshold` (confirming the outage is *real* and *still actively burning*)!

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 07-04
```

Open `work/07-04/obs.go` and implement:
1. `Counter` (`Inc()`, `Add(delta float64)`, `Value() float64`) — thread-safe monotonic counter.
2. `Histogram` (`NewHistogram(bounds []float64)`, `Observe(v float64)`, `Quantile(q float64) float64`, `Merge(other *Histogram) error`, `Count() uint64`, `Sum() float64`).
3. `Registry` (`NewRegistry()`, `Counter(name, labels)`, `Histogram(name, labels, bounds)`, `ExposePrometheus() string`).
4. W3C Trace Context + Tracer:
   - `FormatTraceparent(tc TraceContext) string` & `ParseTraceparent(header string) (TraceContext, error)`
   - `NewTracer(rng *rand.Rand)`, `StartSpan(name string, parent *TraceContext) *Span`, `FinishSpan(s *Span)`, `TraceTree(traceID string) []*Span` (sorted by `StartTime`).
5. `EvaluateBurnRate(sloTarget, shortErrRate, longErrRate, burnThreshold float64) bool`.

Run the automated test suite:
```bash
./learn test 07-04
```

---

## 4. Further Reading
- Beyer et al., *The Site Reliability Workbook*, Chapter 5 (Alerting on SLOs)
- W3C Trace Context Specification (`traceparent`)
