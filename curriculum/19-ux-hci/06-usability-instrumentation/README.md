# Lesson 19-06: Usability Instrumentation: Funnels, Rage Clicks & Task Analytics

**Track:** `19-ux-hci` | **Difficulty:** L3 (Systems Engineer) | **Language:** Python | **Est. Time:** 75 min
**Prerequisite:** 14-03

> Reference: self-contained usability analytics & statistical evaluation
> module using Python's standard library (`math`, `statistics`, `dataclasses`).
> Do not import Track 14 code.

---

## 1. Why This Matters

Qualitative usability testing shows *why* five participants struggled;
quantitative telemetry shows *how many* users struggle in production and whether
a redesign actually improved outcomes. Without disciplined instrumentation,
teams fall into two traps:

1. **Vanity averages and noisy heuristics:** Reporting only mean task time
   hides a bimodal p95 tail where power users finish in 2s and confused users
   burn 45s. Similarly, naive struggle detectors flag normal two-click actions
   or single back-button inspections as "rage clicks" and "backtracking,"
   flooding dashboards with false positives.
2. **Underpowered UX experiments:** Shipping a checkout redesign after testing
   only 15 sessions per variant and claiming `"feels faster"` ignores sampling
   variance. Combining funnel drop-off, median/p95 completion times, and
   low-false-positive struggle detection with **Welch's t-test**, **confidence
   intervals**, and **statistical power analysis** turns UX iteration into
   measurable engineering.

---

## 2. Core Mental Model

### 2.1 Telemetry Pipeline

```text
  Raw InteractionEvent stream (unordered across sessions)
     |
     +--> Group by session_id & sort by timestamp_ms
     |
     +--> [1] Ordered Funnel ------> entered, dropped_off, drop_off_rate, conversion_rate
     +--> [2] Task Times ----------> completion_rate, median_ms, p95_ms, mean_ms
     +--> [3] Struggle Signals ----> rage_click, dead_click, backtracking
     +--> [4] A/B Comparison ------> Welch t, df, p_value, 95% CI, observed_power
```

### 2.2 Ordered Funnels & Task Timing

- **Ordered conversion funnel (`compute_funnel`):** Given ordered `steps`, a
  session enters step `0` when it records a `STEP` event with `step_name == steps[0]`.
  It advances to step `i > 0` only if it already reached step `i - 1` at an
  earlier or equal timestamp (`ts >= prev_ts`). For each step:
  - `dropped_off = 0` for step `0`, else `prev_entered - entered`.
  - `step_retention_rate = 1.0` (if `entered > 0` at step `0`) or `entered / prev_entered`.
  - `drop_off_rate = 0.0` for step `0`, else `1.0 - step_retention_rate`.
  - `conversion_rate = entered / first_entered` (or `0.0` if `first_entered == 0`).
  `overall_conversion = last_entered / first_entered` (or `0.0` when empty).
- **Task-completion times (`compute_task_times`):** Within each session, pair
  each `TASK_START` with the earliest subsequent `TASK_COMPLETE` (recording
  `complete.timestamp_ms - start.timestamp_ms`) or `TASK_ABANDON` (incrementing
  `abandoned_count`). Compute `median_ms`, `p95_ms`, and `mean_ms` over
  completed durations using linear interpolation (`idx = (n - 1) * q`) for
  percentiles (`q = 0.5` and `q = 0.95`).

### 2.3 Low-False-Positive Struggle Detectors

`detect_struggles` isolates genuine friction while suppressing benign actions:

1. **Rage clicks (`StruggleType.RAGE_CLICK`):** `>= rage_min_clicks` (default `3`)
   `CLICK` events in the same session on the **same non-empty `target_id`**
   within `rage_window_ms` (default `1000.0` ms). Coalesce consecutive burst
   clicks into a single signal with `count = burst_len` so a 5-click burst is
   one struggle episode, not three. Deliberate spaced clicks (`> 1000` ms) or
   clicks on different targets do not trigger.
2. **Dead-element clicks (`StruggleType.DEAD_CLICK`):** Any `CLICK` event with
   `interactive=False`.
3. **Backtracking / pogo-sticking (`StruggleType.BACKTRACKING`):** Consecutive
   `NAVIGATE` screen transitions within `backtrack_window_ms` (default `30000.0` ms)
   that perform at least `backtrack_min_cycles` (default `2`) return trips to
   previously visited screens (e.g., `A -> B -> A -> B -> A`). Requiring `>= 2`
   cycles avoids false positives on normal single-item inspection (`A -> B -> A`).

### 2.4 Statistical Rigor (Pure Stdlib Welch's t-Test & Power)

`compare_variants(control, treatment, *, alpha=0.05, target_power=0.80)`:
- Computes Welch's `t_stat = (mean_t - mean_c) / se` where
  `se = sqrt(s_c^2 / n_c + s_t^2 / n_t)`, and Welch-Satterthwaite `df`.
- Computes the exact two-sided Student-t `p_value` via the regularized
  incomplete beta function `I_x(df / 2, 0.5)` (`x = df / (df + t^2)`), and
  inverts it for `t_crit` to produce `[ci_low, ci_high]` at level `1 - alpha`.
- Estimates `observed_power = (1 - Phi(z_{1-alpha/2} - ncp)) + Phi(-z_{1-alpha/2} - ncp)`
  with `ncp = |diff_mean| / se`, setting `underpowered = observed_power < target_power`.
- `required_sample_size(mde, std_dev, *, alpha=0.05, power=0.80)` returns
  `ceil(2 * ((z_{1-alpha/2} + z_power) * std_dev / mde)^2)` per group.

### 2.5 Failure Modes & Edge Cases

- **Unordered event streams:** Events may arrive out of timestamp order across
  sessions; group by `session_id` and sort stably by `timestamp_ms` first.
- **Unmatched task events & empty inputs:** `TASK_COMPLETE` without a prior
  `TASK_START` is ignored; empty event lists or zero completions return
  `median_ms=None, p95_ms=None, mean_ms=None, completion_rate=0.0`.
- **Invalid statistical inputs:** Fewer than 2 observations in control or
  treatment, `alpha` or `power` outside `(0, 1)`, or non-positive `mde`/`std_dev`
  must raise `ValueError`. Zero variance in both samples with identical means
  returns `t_stat=0.0, p_value=1.0`.

### 2.6 Exact Starter API

- `EventType` (`STEP`, `CLICK`, `NAVIGATE`, `TASK_START`, `TASK_COMPLETE`, `TASK_ABANDON`)
- `StruggleType` (`RAGE_CLICK`, `DEAD_CLICK`, `BACKTRACKING`)
- `InteractionEvent(session_id, timestamp_ms, event_type, target_id="", screen="", interactive=True, step_name=None, variant="control")`
- `FunnelStepReport(step_name, entered, dropped_off, conversion_rate, step_retention_rate, drop_off_rate)`
- `FunnelReport(steps, total_sessions, completed_sessions, overall_conversion)`
- `TaskTimeStats(completed_count, abandoned_count, completion_rate, median_ms, p95_ms, mean_ms)`
- `StruggleSignal(session_id, kind, target_id, timestamp_ms, count)`
- `ABComparisonReport(control_n, treatment_n, control_mean, treatment_mean, diff_mean, ci_low, ci_high, t_stat, df, p_value, significant, observed_power, underpowered)`
- `VariantSummary(variant, funnel, task_times, struggles)`
- `ExperimentReport(control, treatment, task_time_comparison)`
- `compute_funnel(events, steps) -> FunnelReport`
- `compute_task_times(events) -> TaskTimeStats`
- `detect_struggles(events, *, rage_min_clicks=3, rage_window_ms=1000.0, backtrack_min_cycles=2, backtrack_window_ms=30000.0) -> tuple[StruggleSignal, ...]`
- `compare_variants(control, treatment, *, alpha=0.05, target_power=0.80) -> ABComparisonReport`
- `required_sample_size(mde, std_dev, *, alpha=0.05, power=0.80) -> int`
- `evaluate_experiment(events, funnel_steps, *, control_variant="control", treatment_variant="treatment", alpha=0.05, target_power=0.80) -> ExperimentReport`

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 19-06
```

Open `work/19-06/usability.py` and implement the funnel builder, task-time
statistics, struggle detectors, and stdlib Welch t-test / power evaluator per
§2. Run:

```bash
./learn test 19-06
./learn test 19-06 --solution
```

---

## 4. Further Reading

- Ron Kohavi, Diane Tang, Ya Xu, *Trustworthy Online Controlled Experiments* — A/B power, Welch's t-test, and guardrail metrics.
- Nielsen Norman Group, "Success Rate & Time-on-Task Usability Metrics."
- Jeff Sauro & James R. Lewis, *Quantifying the User Experience* — confidence intervals for task completion times and rates.
