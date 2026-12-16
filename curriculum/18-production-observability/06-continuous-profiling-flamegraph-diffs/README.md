# Lesson 18-06: Continuous Profiling & Differential Flamegraphs (Pyroscope & Parca)

**Track:** `18-production-observability` | **Difficulty:** L3 (Systems Engineer) | **Language:** Python | **Est. Time:** 75 min
**Prerequisite:** 18-01, 03-04

> Reference: 03-06 folded stack samples into flamegraphs for one snapshot. Continuous profiling (Pyroscope, Parca, pprof) keeps those samples forever — the interesting question becomes *what changed between releases*.

---

## 1. Why This Matters

A flamegraph answers "where does time go?" A **differential flamegraph** answers "where did time *start* going since v1?" — the highest-value question in performance regression hunting. Comparing two releases naively by raw sample counts is wrong: the canary may serve twice the traffic, doubling every stack while nothing actually regressed. Normalizing each profile by its own total (shares of total samples) removes the traffic factor. Continuous-profiling systems emit the folded-stack format Brendan Gregg popularized: one sampled stack per line, frames separated by `;`, sample count last. This lesson parses that format, attributes cost both **inclusive** (every prefix of a stack) and **self/exclusive** (leaves only), and computes normalized differentials that isolate planted CPU and allocation regressions.

---

## 2. Core Mental Model

### 2.1 Folded stacks are a flattened prefix tree

```
main;request;handler;db_query 120
main;request;handler;cache_hit 30
main;startup 10
```

Each line is a root→leaf path in a prefix tree (trie) with a weight. Merging lines with identical stacks sums their counts — a profile is just `dict[tuple[str, ...], int]` mapping stack paths to samples.

### 2.2 Inclusive vs. self attribution

```text
stack main;request;handler  samples=100
  inclusive: main += 100, main;request += 100, main;request;handler += 100
  self:      only main;request;handler += 100
```

Inclusive counts answer "how much total time flows through this frame?", self counts answer "how much time is spent *in* this frame itself?". Hotspots can be ranked by either; percentages for inclusive rankings are still relative to the profile's total samples, so root `main` is always 100%.

### 2.3 Normalized differential

For every stack prefix present in either profile:

```text
delta_pct_points = candidate_samples/candidate_total*100
                 - baseline_samples/baseline_total*100
```

A path whose share grows is a regression candidate; whose share shrinks, an improvement. Because both sides are normalized, uniform traffic growth (every path ×2) yields delta ≈ 0 everywhere — exactly the invariance a regression detector needs. `find_regressions`/`find_improvements` rank by delta magnitude and apply a minimum delta threshold so noise-level wiggles don't page anyone.

**Edge cases:** blank lines and `#` comments are skipped. Malformed lines (missing count, non-integer or non-positive count, empty frame) raise `ValueError`. `to_folded` rejects invalid frames (whitespace-only, containing `;` or newlines) and non-integer/bool/non-positive counts. Differentials require both totals > 0, `top_n >= 0`, and `min_delta_percent_points >= 0` (`top_n=0` returns `[]`). Note that inclusive differentials propagate leaf regressions up to ancestor prefixes, so leaf paths tie with ancestors that only own that leaf.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 18-06
```

Open `work/18-06/profiling.py` and implement:

1. **Parse/emit** — `parse_folded(text) -> dict[tuple[str, ...], int]` (duplicate stacks aggregate), `to_folded(profile) -> str` (stacks sorted, round-trips through `parse_folded`), `total_samples(profile)`, `combine_profiles(a, b)`.
2. **Attribution** — `inclusive_counts(profile)` (every prefix), `self_counts(profile)` (leaves only), `hotspots(profile, top_n=10, by="self") -> list[Hotspot]` with `Hotspot(path, samples, percent)`; `by` must be `"self"` or `"inclusive"`.
3. **Differential** — `differential(baseline, candidate) -> list[DiffEntry]` over the union of inclusive paths, `DiffEntry(path, baseline_samples, candidate_samples, baseline_percent, candidate_percent, delta_percent_points)`, sorted by `|delta|` descending then path. `find_regressions(baseline, candidate, min_delta_percent_points=0.0, top_n=10)` (delta > threshold, ranked by delta desc) and `find_improvements(...)` (delta < −threshold, most negative first).

Run the automated test suite:

```bash
./learn test 18-06
```

---

## 4. Further Reading

- B. Gregg, "Flame Graphs" and the `flamegraph.pl` / differential flame graph write-ups — folded-stack format, the red/blue differential coloring, and why normalization matters.
- Pyroscope / Grafana documentation, "Continuous profiling" — always-on sampled stacks in production.
- Parca.dev and Polarsignals — eBPF-based continuous profiling with Prometheus-style data models.
- Go `runtime/pprof` and `net/http/pprof` — the sampling profiler format most continuous systems ingest.
