# Hints for 18-06: Continuous Profiling & Differential Flamegraphs (Pyroscope & Parca)

## Level 1 — Paths Are Tuples, Prefixes Are Inclusive Counts

Represent a profile as `dict[tuple[str, ...], int]`: the folded line
`main;request;handler 120` becomes key `("main", "request", "handler")`.
Parsing splits each line at its *last* space (`str.rpartition(" ")`) because
frame names may themselves contain spaces, then splits the stack part on `;`.
Inclusive counts are a nested loop — for every stack, add its samples to every
prefix `stack[:k]` for `k in 1..len(stack)`. Self counts are the profile as-is
(leaf attribution). Percentages always divide by the profile's total samples,
even for inclusive rankings, so a root frame correctly reports 100.0%.

## Level 2 — Normalization Is the Whole Differential Trick

`differential` builds inclusive counts for both profiles, takes the union of
paths, and converts each side to a percentage of *its own* total before
subtracting. That single normalization decision is what makes the comparison
meaningful under traffic shifts: if candidate is baseline with every count
doubled, every delta is exactly 0. Sort the report by `abs(delta)` descending
with the path tuple as tie-breaker so output is deterministic. Regressions are
entries with `delta > min_delta_percent_points`; improvements mirror with
`delta < -min_delta_percent_points`. Treat empty profiles (total 0) as an error
for differentials — percentages would divide by zero — but `hotspots` on an
empty profile simply returns `[]`.

### Validation checklist

- Line without a separating space, non-integer count, count `<= 0`,
  empty frame (`a;;b` or a leading/trailing `;`): `ValueError`
- `by` not in `{"self", "inclusive"}`: `ValueError`
- `top_n < 0`: `ValueError`; `top_n == 0`: `[]`

## Level 3 — Core Loops

```python
def parse_folded(text):
    profile = {}
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        stack_part, sep, count_part = line.rpartition(" ")
        if not sep:
            raise ValueError(f"line {lineno}: missing sample count")
        try:
            count = int(count_part)
        except ValueError:
            raise ValueError(f"line {lineno}: bad sample count {count_part!r}")
        frames = tuple(f.strip() for f in stack_part.split(";"))
        if count <= 0 or not all(frames):
            raise ValueError(f"line {lineno}: invalid stack or count")
        profile[frames] = profile.get(frames, 0) + count
    return profile

def inclusive_counts(profile):
    out = {}
    for stack, count in profile.items():
        for k in range(1, len(stack) + 1):
            prefix = stack[:k]
            out[prefix] = out.get(prefix, 0) + count
    return out
```

Pitfall: rank hotspots by `(percent or samples)` descending but break ties by
the path tuple itself — Python sorts tuples lexicographically, which gives you
a stable, test-friendly order for free.
