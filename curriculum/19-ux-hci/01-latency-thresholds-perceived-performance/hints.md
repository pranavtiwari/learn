# Hints for 19-01: Latency Thresholds & Perceived Performance (100ms / 1s / 10s)

## Level 1 — Bands Are Inclusive Ceilings

Write the classifier as a chain of `<=` comparisons against 100, 1000, 10000,
checked fastest-first, so 100 lands in INSTANT and 1000 in FLOW. Validate with
`math.isfinite` plus a `< 0` check before comparing — `float("nan")` would
otherwise slip through every `<=` test and land in EXCEEDED by accident.

## Level 2 — Perceived = Actual Minus Hiding, Feedback Is Separate

Keep three quantities apart: actual latency (the band), perceived latency
(after prefetch subtraction, then the optimistic cap at 100ms, applied only
when safe), and feedback time (0 for skeleton/safe-optimistic/progress,
`first_feedback_ms` if set, else infinity). Timeliness compares feedback time
against the *actual* band's deadline — a skeleton does not shorten a 4s load,
it only makes the first 100ms honest.

## Level 3 — Recommendation Tree & Edge Cases

```python
def recommend...:
    if passes_or_actual_le_100: return "none"
    if optimistic_safe and not optimistic: return "optimistic"
    if not skeleton and actual <= 1000: return "skeleton"
    if not prefetched and lead > 0 and actual - lead <= budget: return "prefetch"
    if not progress: return "progress"
    return "prefetch" if lead > 0 else "progress"
```

Pitfalls: (a) unsafe optimistic must not cap perceived latency and must add
the `"unsafe-optimistic"` violation; (b) score floors at 0; (c) `audit_screens`
of an empty list passes vacuously; (d) keep violation strings exactly as
documented — tests compare them verbatim.
