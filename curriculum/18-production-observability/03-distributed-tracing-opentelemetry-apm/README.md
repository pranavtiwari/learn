# Lesson 18-03: Distributed Tracing & APM (OpenTelemetry, Jaeger, Tempo & New Relic)

**Track:** `18-production-observability` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 75 min
**Prerequisite:** 18-01, 00-03

> Reference: W3C Trace Context Recommendation (`traceparent`); OpenTelemetry specification; Jaeger / Grafana Tempo trace waterfall model.

---

## 1. Why This Matters

Metrics say latency rose; logs say which requests failed. Only a **trace** — one trace_id stitching every span across services — shows *where* the time went: 900 ms in `db.query`, 60 ms in `auth`, or 300 ms simply waiting because a parent span awaited sequential children it could have parallelized.

That stitching depends on context propagation being byte-exact. A malformed `traceparent` silently orphans spans into separate traces, and head-based sampling discards exactly the error and p99 traces you debug with. This lesson implements propagation, tree reconstruction, critical-path attribution, and tail-based sampling.

---

## 2. Core Mental Model

```text
traceparent: 00-<32 hex trace_id>-<16 hex span_id>-<2 hex flags>
             00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01   (01 = sampled)

root span [0, 1000)
  |- auth.verify   [10, 70)     self-time 60
  |- db.query      [70, 60+970) self-time 900  <- critical path
  |    |- pool.wait [80, 200)   self-time 120
  '- serialize     [980, 1000)  self-time 20
```

### 2.1 W3C propagation

`parse_traceparent` accepts version `00` only, requires lowercase-compatible hex (normalized to lowercase), non-zero trace/span ids, and exactly 4 `-`-separated fields. `extract_context` looks up `traceparent` case-insensitively in a header mapping. `format_traceparent` renders the canonical header.

### 2.2 Trees, self-time, critical path

`build_children(spans)` maps `parent_id -> [children]` sorted by `(start_us, span_id)`; duplicate span ids raise `ValueError`. `self_time_us(span, children)` subtracts the *union* of child intervals clipped to the span (overlapping children are not double-subtracted). `critical_path(spans)` enumerates root-to-leaf paths (roots are spans whose parent is `None` or missing) and returns the path maximizing total self-time along it (ties broken by span-id sequence) — the chain that actually accounts for the latency. `trace_duration_us` is `max(end) - min(start)`, `0` for empty input.

### 2.3 Tail-based sampling

`should_sample_trace(spans, policy)` decides *after* the trace completes: keep all error traces (if enabled), keep traces at/over `slow_threshold_us`, else keep a deterministic fraction by hashing `trace_id` (md5, first 8 bytes) modulo 10_000 against `probabilistic_rate`. Same trace_id always gets the same decision.

### Failure Modes & Edge Cases

- Uppercase hex is normalized; all-zero ids, wrong lengths, non-hex, version != `00`, extra fields: `ValueError`.
- Span `end_us < start_us` or invalid ids/status raise `ValueError` at construction.
- Orphan spans (parent missing) are treated as roots by `critical_path`; cycles are not specially handled — inputs are assumed acyclic trees.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 18-03
```

Open `work/18-03/tracing.py` and implement (stdlib only):

1. **Propagation:** `TraceContext` (frozen: `trace_id`, `span_id`, `sampled`, `tracestate=""`), `parse_traceparent`, `format_traceparent`, `extract_context`, `inject_context`.
2. **Tracer:** `Span` (frozen-ish dataclass with `__post_init__` validation), `Tracer.start_span(name, parent=None, service="app", start_us=0) -> Span` generating deterministic counter-based hex ids, `Tracer.finish_span(span, end_us, status="ok")`, `Tracer.spans` property, `span_context(span)`.
3. **Analysis:** `build_children`, `self_time_us`, `critical_path`, `trace_duration_us`, `is_error_trace`.
4. **Sampling:** `TailSamplingPolicy(keep_all_errors=True, slow_threshold_us=None, probabilistic_rate=0.0)` and `should_sample_trace(spans, policy)`.

Run the automated test suite:

```bash
./learn test 18-03
```

---

## 4. Further Reading

- W3C, *Trace Context* Recommendation — the `traceparent` wire format.
- OpenTelemetry Specification, *Context Propagation* and *Sampling*.
- Jaeger Documentation, *Data Model* (spans, process, tags) and critical-path analysis.
