# Hints for 18-03: Distributed Tracing & APM

## Level 1 — One Header, Three Parts That Matter

Split `traceparent` on `-` into exactly four fields: version, trace id, span id, flags. The sampled bit is `int(flags, 16) & 1`. Storage is lowercase; validation is length + hex + non-zero. A tracer that derives ids from a monotonically increasing counter (`f"{n:016x}"`) gives deterministic tests without randomness.

## Level 2 — Self-Time Needs Interval Union, Critical Path Needs Greedy Descent

Children may overlap, so merge clipped child intervals before subtracting from the parent duration. For the critical path, enumerate root-to-leaf paths and pick the one with maximum total self-time — a leaf merely ending at the trace end (20 µs of serialization) must not beat the DB chain that owns 900 µs. Tail sampling hashes the trace id with md5 so the decision is stable across processes (Python's `hash()` is salted per run).

### Validation checklist

- Trace id not 32 hex chars or all zeros, span id not 16: `ValueError`
- `end_us < start_us`, duplicate span id in `build_children`: `ValueError`
- `probabilistic_rate` outside `[0, 1]`: `ValueError`

## Level 3 — Core Loops

```python
def self_time_us(span, children):
    intervals = sorted((max(c.start_us, span.start_us), min(c.end_us, span.end_us)) for c in children)
    used, cur = 0, None
    for s, e in intervals:
        if e <= s: continue
        if cur is None: cur = [s, e]
        elif s <= cur[1]: cur[1] = max(cur[1], e)
        else: used += cur[1] - cur[0]; cur = [s, e]
    if cur: used += cur[1] - cur[0]
    return (span.end_us - span.start_us) - used
```

Pitfall: `Tracer.finish_span` should validate `end_us >= start_us` and return the finished span; children created from a parent context inherit the parent's trace id.
