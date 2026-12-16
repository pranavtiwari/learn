# Lesson 18-06: Continuous Profiling & Differential Flamegraphs (Pyroscope & Parca)

**Track:** `18-production-observability` | **Difficulty:** L3 (Systems Engineer) | **Language:** Python | **Est. Time:** 75 min
**Prerequisite:** 18-01, 03-04

> Reference: 03-06 folded stack samples into flamegraphs for one snapshot. Continuous profiling (Pyroscope, Parca, pprof) keeps those samples forever — the interesting question becomes *what changed between releases*.

---

## 1. Why This Matters

Metrics tell you CPU saturation jumped from 45% to 82%, and distributed traces tell you `/checkout` slowed down by 140 ms—but neither tells you *which function* inside the process started burning CPU or allocating gigabytes of temporary objects. Continuous profilers like Grafana Pyroscope, Parca, and Go `pprof` solve that by sampling live call stacks at low overhead (typically 19–99 Hz) and storing time-indexed profiles across every release.

During a canary rollout, raw sample counts are misleading. If the baseline service handled 1,000 RPS and the canary handles 2,000 RPS (or ran for twice the scrape window), every call stack in the canary doubles in raw sample count even when per-request efficiency is identical. Comparing raw counts would page engineers over traffic growth alone.

A **differential flamegraph** solves this by normalizing every stack path by its profile's total sample count first. Subtracting baseline percentage share from candidate percentage share isolates true regressions (a newly introduced N+1 `db_query` or accidental regex recompilation) while remaining completely invariant to uniform traffic scaling.

---

## 2. Core Mental Model

### 2.1 Folded Stacks as a Prefix Trie

Continuous-profiling ingestion pipelines commonly normalize profiles into Brendan Gregg's **folded-stack** text format—one semicolon-delimited root-to-leaf call stack and positive integer count per line:

```text
# sampled stacks
main;request;handler;db_query 120
main;request;handler;cache_hit 30
main;request;other 50

main;startup 10
main;request;handler;db_query 5
```

Each line represents a leaf path in a call-stack prefix tree (trie). Notice two lines with the identical stack `main;request;handler;db_query`: parsing aggregates duplicates (`120 + 5 = 125`), yielding a canonical `Profile` dictionary `dict[tuple[str, ...], int]` with `total_samples = 215`.

Wait-free frame names in real binaries often contain spaces (such as `do work (inline)` or `std::vector<int>::push_back (inlined)`). Parsers therefore split on the **rightmost** whitespace separating the stack string from the trailing integer count (`line.rsplit(None, 1)`), never on arbitrary spaces inside frame names. Serializing back via `to_folded` sorts stacks lexicographically so profiles round-trip deterministically and diff cleanly in version control.

### 2.2 Inclusive vs. Self (Exclusive) Attribution

Every sample captured at leaf `main;request;handler;db_query` means `main`, `request`, `handler`, and `db_query` were *all* on the call stack at the instant of sampling—but `db_query` was the function actively executing on CPU. This splits attribution into two distinct views:

| Attribution Mode | What It Counts | Root `("main",)` Share | Question Answered |
|---|---|---|---|
| **Inclusive** (`inclusive_counts`) | Sums leaf samples into *every* non-empty prefix `(f1,)`, `(f1, f2)`, ..., `(f1, ..., fk)` | Always `100.0%` | "How much total work flows through this call path?" |
| **Self / Exclusive** (`self_counts`) | Copies only leaf counts (time spent *directly* in the terminal frame) | `0` unless `("main",)` itself appears as a leaf | "Which exact leaf path is burning CPU directly?" |

**Important subtlety:** A prefix can appear *both* as an intermediate caller and as a leaf in its own right! Suppose `a = {("main", "req"): 20, ("main", "req", "db"): 80}` (total = 100):
- `self_counts(a)[("main", "req")]` is `20` (20% of time spent directly inside `req` without calling `db`).
- `inclusive_counts(a)[("main", "req")]` is `20 + 80 = 100` (100% of time executing `req` or its callee `db`).

`hotspots(profile, top_n=10, by="self"|"inclusive")` ranks paths by sample count descending, breaking ties lexicographically by `path` so rankings are strictly deterministic.

### 2.3 Normalized Differentials & Regression Detection

To compare a `baseline` release against a `candidate` release, compute `inclusive_counts` on both profiles and iterate over the **union** of all inclusive stack prefixes present in either profile:

```text
baseline_pct  = baseline_inc.get(path, 0)  / baseline_total  * 100.0
candidate_pct = candidate_inc.get(path, 0) / candidate_total * 100.0
delta_pct_pts = candidate_pct - baseline_pct
```

**Worked trace:** Consider a canary serving **2×** total samples (`1,000` baseline → `2,000` candidate) where a new `db_query` path appears:

| Inclusive Path | Baseline (Total=1000) | Candidate (Total=2000) | Delta (Percentage Points) | Interpretation |
|---|---:|---:|---:|---|
| `("main",)` | 1000 (`100.0%`) | 2000 (`100.0%`) | `0.0` | Root always unchanged |
| `("main", "request", "db_query")` | 0 (`0.0%`) | 1100 (`55.0%`) | `+55.0` | **Top regression** (brand-new hotspot) |
| `("main", "request", "handler")` | 800 (`80.0%`) | 800 (`40.0%`) | `-40.0` | Relative share shrank even though raw count stayed 800! |
| `("main", "request", "cache")` | 200 (`20.0%`) | 100 (`5.0%`) | `-15.0` | Relative share dropped |

Meanwhile, if `candidate` simply doubled every stack in `baseline` (`handler: 1600`, `cache: 400`), every single path yields `delta_pct_pts == 0.0`—zero false-positive alerts. `find_regressions` filters entries with `delta_percent_points > min_delta_percent_points` (ranked hottest first), and `find_improvements` filters `delta_percent_points < -min_delta_percent_points` (most negative first), suppressing noisy sub-threshold jitter.

### Failure Modes & Edge Cases

- **Parent propagation ties:** Because `differential` operates on inclusive counts, a regression inside `a;b;leaf` raises `a;b` and `a` by the same percentage points if `a;b` has no other children. That is expected in differential flamegraphs—inspecting `|delta|` and path depth reveals where the regression enters the call tree.
- **Python `bool` is a subclass of `int`:** `isinstance(True, int)` evaluates to `True`! In `to_folded` (and count validation), explicitly reject `isinstance(count, bool)` alongside non-integers and `count <= 0`.
- **Malformed folded lines & invalid frames:** `parse_folded` skips empty/whitespace-only lines and `#` comments, but raises `ValueError` on missing counts, non-integer or `<= 0` counts, or empty frame segments (`";main 5"`, `"main;;req 5"`, `"main; 5"`). `to_folded` raises `ValueError` on empty tuple paths `()`, whitespace-only frames, or frames containing `;` or `\n`/`\r`.
- **Empty profile division by zero:** `differential`, `find_regressions`, and `find_improvements` must raise `ValueError` if either `baseline` or `candidate` has `total_samples == 0` (while `hotspots({}, top_n=5)` returns `[]` cleanly).
- **Non-mutating `combine_profiles` & `self_counts`:** Both must return fresh `dict` copies without mutating caller inputs, and reject negative/invalid counts or negative `top_n` / `min_delta_percent_points`.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 18-06
```

Open `work/18-06/profiling.py` and implement using Python stdlib only (preserving `Profile`, `Hotspot`, and `DiffEntry`):

1. **Parsing & Serialization:**
   - `parse_folded(text: str) -> Profile` — skip blank and `#` comment lines, validate frame segments and positive integer counts, sum duplicate stacks.
   - `to_folded(profile: Mapping[tuple[str, ...], int]) -> str` — validate keys/counts, sort stacks lexicographically, render `"f1;f2 count\n"` (or `""` if empty).
   - `total_samples(profile)` & `combine_profiles(a, b) -> Profile` — sum sample counts non-destructively (validating non-negative/positive invariants).
2. **Attribution & Hotspots:**
   - `inclusive_counts(profile) -> Profile` — credit every non-empty prefix of each stack.
   - `self_counts(profile) -> Profile` — return a validated copy of leaf counts.
   - `hotspots(profile, top_n=10, by="self") -> list[Hotspot]` — validate `by in {"self", "inclusive"}` and `top_n >= 0`; sort by `(-samples, path)`.
3. **Differential Analysis:**
   - `differential(baseline, candidate) -> list[DiffEntry]` — reject empty profiles (`ValueError`); compute normalized inclusive percentages over the union of prefixes, sorted by `(-abs(delta_percent_points), path)`.
   - `find_regressions(baseline, candidate, min_delta_percent_points=0.0, top_n=10)` & `find_improvements(...)` — validate `top_n >= 0` and `min_delta_percent_points >= 0`, filter strictly past threshold, and sort by delta (descending for regressions, ascending for improvements, ties broken by `path`).

Run the automated test suite:

```bash
./learn test 18-06
```

---

## 4. Further Reading

- [`../../../guides/observability-stack.md`](../../../guides/observability-stack.md) — how continuous profiling fits alongside metrics, traces, and logs in production debugging.
- Brendan Gregg, *Flame Graphs* (CACM, 2016) & *Differential Flame Graphs* — the folded-stack format, red/blue differential semantics, and scale normalization.
- Grafana Pyroscope Documentation, *Continuous Profiling* — always-on stack ingestion, label-indexed queries, and release comparisons.
- Parca / Polar Signals Documentation — eBPF whole-system continuous profiling and pprof storage models.
- Go `runtime/pprof` & `net/http/pprof` — the sampling profile format most continuous profilers ingest.
