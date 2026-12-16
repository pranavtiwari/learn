# Hints for 19-06: Usability Instrumentation: Funnels, Rage Clicks & Task Analytics

## Level 1 — Normalize Before Aggregating

Always group `InteractionEvent` records by `session_id` and sort each session's
list stably by `timestamp_ms` before running funnel, task-time, or struggle
logic. Never assume the input stream is already sorted, and make sure funnel
matching advances a pointer `step_idx` sequentially (`0 -> 1 -> ...`) so a user
jumping directly to `steps[2]` without passing `steps[0]` and `steps[1]` does
not inflate conversion.

## Level 2 — Coalescing Bursts and Suppressing False Positives

For rage clicks, track clicks per `(session_id, target_id)` using a sliding
window `[left, right]` over sorted timestamps. Once `right - left + 1 >= rage_min_clicks`,
extend the burst forward while the next click still lands within `rage_window_ms`
of the burst start (or sliding window), emit one `StruggleSignal` with the total
burst count, and jump `left` past the burst. For backtracking, collapse
consecutive identical `NAVIGATE` screens first, then count `A -> B -> A` return
bounces within `backtrack_window_ms` and only emit once `cycles >= backtrack_min_cycles`.

## Level 3 — Exact Student-t p-Values and Confidence Intervals in Stdlib

```python
# Two-sided Student-t p-value from regularized incomplete beta I_x(df/2, 0.5):
x = df / (df + t_stat * t_stat)
p_value = _betainc(df / 2.0, 0.5, x)
```

Implement `_betainc` with `math.lgamma` and Lentz's continued fraction (applying
the symmetry identity `1 - _betainc(b, a, 1 - x)` when `x > (a + 1)/(a + b + 2)`).
Then find `t_crit` by bisecting `t > 0` until `_betainc(df / 2, 0.5, df / (df + t*t)) == alpha`,
and find normal quantiles `norm_ppf(p)` by bisecting `0.5 * (1 + math.erf(z / sqrt(2))) == p`.
Watch edge cases: empty lists for `compute_funnel` / `compute_task_times`, and
zero variance (`se == 0`) in `compare_variants`.
