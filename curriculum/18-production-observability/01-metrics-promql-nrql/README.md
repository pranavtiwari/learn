# Lesson 18-01: Metrics, Histograms & PromQL / NRQL Queries (Prometheus & New Relic)

**Track:** `18-production-observability` | **Difficulty:** L1 (Foundations) | **Language:** Python | **Est. Time:** 60 min
**Prerequisite:** 01-02

> Reference: Prometheus exposition format and PromQL `rate()` / `histogram_quantile()` semantics; New Relic NRQL aggregations.

---

## 1. Why This Matters

Every dashboard, alert, and SLO in this track rests on three primitives: **counters** (monotonic events), **gauges** (current values), and **histograms** (distributions). Get their semantics wrong — treat a counter reset as a drop, or explode labels with `user_id` — and rates go negative, quantiles lie, and the TSDB runs out of memory.

Prometheus rules are simple but strict: counters only increase (a restart resets them to 0), histograms are stored as *cumulative* bucket counts, and label cardinality multiplies series count. This lesson builds that model exactly.

---

## 2. Core Mental Model

```text
registry series key = (metric_name, frozenset(labels.items()))
  http_requests_total{method="GET", status="200"}   -> counter value
  queue_depth{queue="jobs"}                          -> gauge value
  request_duration_seconds{route="/pay"}             -> histogram

exposition (sorted by name, then label string):
  http_requests_total{method="GET",status="200"} 42
  request_duration_seconds_bucket{le="0.1",route="/pay"} 7
  request_duration_seconds_bucket{le="+Inf",route="/pay"} 10
  request_duration_seconds_sum{route="/pay"} 3.25
  request_duration_seconds_count{route="/pay"} 10
```

### 2.1 Counter rate across resets

`counter_rate(samples, window_start, window_end)` filters samples into the window, sorts by timestamp, and sums increases: a normal step adds `v[i]-v[i-1]`; a **reset** (`v[i] < v[i-1]`) adds `v[i]` (the counter restarted at 0 then rose to `v[i]`). Divide by `last_ts - first_ts`. Fewer than 2 samples or zero duration returns `0.0`.

### 2.2 Histogram quantile

Buckets are finite ascending bounds with **cumulative** counts. `histogram_quantile(q, buckets, counts)` finds the first bucket whose cumulative count reaches `q * total`, then linearly interpolates inside it. If that bucket is `+Inf`, it returns the largest finite bucket bound. Empty total returns `nan`. `q` outside `[0, 1]` raises `ValueError`.

### 2.3 Cardinality guard

A new series (new name+labels) beyond `max_series` raises `CardinalityError` (a `ValueError`). Updating existing series never triggers it. This is the guard that stops `user_id` / `request_id` label explosions.

### Failure Modes & Edge Cases

- Counter increments must be finite and `>= 0`; gauge/histogram values must be finite; histogram observations must be `>= 0`.
- Metric and label names must match `[a-zA-Z_:][a-zA-Z0-9_:]*`; label values must be strings. Booleans are rejected as numbers.
- Re-observing a histogram with different buckets raises `ValueError`.
- `sum_by_label` groups missing labels under `""`.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 18-01
```

Open `work/18-01/metrics.py` and implement (stdlib only):

1. **Types:** `CardinalityError`, `HistogramSnapshot` (frozen dataclass: `buckets`, `counts` cumulative tuple, `total_count`, `sum`), and `MetricsRegistry(max_series=1000)` with:
   - `inc_counter(name, amount=1.0, labels=None) -> float`
   - `set_gauge(name, value, labels=None) -> float` and `add_gauge(name, amount, labels=None) -> float`
   - `observe_histogram(name, value, labels=None, buckets=DEFAULT_BUCKETS) -> HistogramSnapshot`
   - `get(name, labels=None) -> float` (`0.0` if absent), `histogram(name, labels=None) -> HistogramSnapshot`, `series_count() -> int`, `exposition() -> str`
2. **Query helpers:** `counter_rate(samples, window_start, window_end)`, `histogram_quantile(q, buckets, counts)`, `sum_by_label(series, label)` where `series` is a list of `(labels, value)` pairs.
3. `DEFAULT_BUCKETS` exponential bounds `(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)`.

Run the automated test suite:

```bash
./learn test 18-01
```

---

## 4. Further Reading

- Prometheus Documentation, *Metric Types* and *Exposition Formats*.
- Prometheus Documentation, *Querying Basics*: `rate()`, `histogram_quantile()`, aggregations (`sum by`).
- New Relic Documentation, *NRQL: Time series and histogram functions*.
