# Lesson 19-01: Latency Thresholds & Perceived Performance (100ms / 1s / 10s)

**Track:** `19-ux-hci` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 75 min  
**Prerequisite:** 00-05, 15-03

> Reference: [Latency Numbers Every Programmer Should Know](../../../guides/latency-numbers.md); Jakob Nielsen, *Response Times: The 3 Important Limits*. Self-contained perceived-performance evaluator: screens are plain dataclasses defined locally without importing Track 15.

---

## 1. Why This Matters

Hardware latency numbers tell you how fast a server or frame pipeline finishes; **human perception thresholds** tell you what the user actually experiences. Jakob Nielsen's three cognitive boundaries have governed interactive computing for decades:

- **<= 100 ms (`INSTANT`):** The user perceives the system as reacting directly—typing, hovering, toggling a switch. No intermediate indicator is needed.
- **<= 1,000 ms (`FLOW`):** The user notices a brief pause, yet keeps their train of thought intact—provided the interface acknowledges the action within 100 ms.
- **<= 10,000 ms (`ATTENTION`):** Beyond 1 second, uninterrupted flow breaks; attention holds up to 10 seconds only if a progress indicator appears within 1,000 ms.
- **> 10,000 ms (`EXCEEDED`):** Users abandon the task or assume the application froze unless shown progress plus an explicit deadline/estimate.

Most performance dashboards track only raw completion latency (`actual_ms`). Yet a screen that renders a skeleton in 40 ms and finishes loading data in 2,500 ms *feels* responsive and honest, whereas a blank screen frozen for 900 ms *feels* broken even though it finishes sooner. This lesson builds an evaluator that separates **actual latency**, **perceived latency**, and **feedback timeliness**, scores screens against explicit budgets, and recommends the cheapest effective UI mitigation.

---

## 2. Core Mental Model

### 2.1 Response-Time Bands and Required Feedback

```text
actual_ms:  0 ──────── 100 ────────── 1000 ────────── 10000 ─────────>
Band:       INSTANT     FLOW           ATTENTION       EXCEEDED
Feedback:   "none"      "immediate-    "progress-      "progress-indicator-
                         acknowledge-   indicator"      with-deadline"
                         ment"
Deadline:   100 ms      100 ms         1000 ms         1000 ms
Budget:     100 ms      1000 ms        10000 ms        10000 ms
```

- `classify_latency(ms)` assigns inclusive upper bounds: `ms <= 100` -> `Band.INSTANT`, `<= 1000` -> `Band.FLOW`, `<= 10000` -> `Band.ATTENTION`, else `Band.EXCEEDED`. Negative or non-finite inputs (`NaN`, `inf`, `-inf`) raise `ValueError`.
- `required_feedback(band_or_ms)` accepts either a `Band` or a latency `float` and returns `"none"`, `"immediate-acknowledgement"`, `"progress-indicator"`, or `"progress-indicator-with-deadline"`.
- `feedback_deadline_ms(band_or_ms)` returns `100.0` for `INSTANT`/`FLOW` and `1000.0` for `ATTENTION`/`EXCEEDED`.

### 2.2 Perceived Latency vs. Feedback Timeliness

Each `Screen` captures both completion latency and UX mitigations (`skeleton`, `optimistic`, `optimistic_safe`, `prefetched`, `prefetch_lead_ms`, `progress`, `first_feedback_ms`). Keeping **perceived latency** and **feedback time** distinct is the central invariant:

1. **`perceived_latency_ms(screen)`** models techniques that actually shorten the wait:
   - **Prefetch:** If `screen.prefetched` is true, subtract `prefetch_lead_ms` clamped at `0.0`: `p = max(0.0, actual_ms - prefetch_lead_ms)`.
   - **Optimistic UI:** If `screen.optimistic and screen.optimistic_safe`, cap `p = min(p, 100.0)` because the predicted result renders immediately. An *unsafe* optimistic update (`optimistic=True, optimistic_safe=False`) hides nothing because rollback would violate correctness.
2. **`feedback_time_ms(screen)`** models when the user first receives visual acknowledgement:
   - `0.0` if `(optimistic and optimistic_safe)` or `skeleton` is true;
   - else `first_feedback_ms` if provided (`not None`);
   - else `0.0` if `progress` is true;
   - else `math.inf` (silent freeze).

Notice the key distinction: a skeleton screen sets `feedback_time_ms = 0.0` (satisfying feedback timeliness), **without** reducing `perceived_latency_ms`. A 2,500 ms screen with `skeleton=True` and `target_band=Band.FLOW` still violates `"exceeds-budget"` (`2500 > 1000`), even though `"missing-feedback"` disappears.

### 2.3 Budget Checker, Violations, and Recommendation Tree

`evaluate_screen(screen)` returns a `ScreenReport` using `budget_ms = BAND_BUDGET_MS[screen.target_band]`. Violations are collected in order using exact strings:

- `"exceeds-budget"`: `perceived_ms > budget_ms`
- `"exceeds-attention-limit"`: `perceived_ms > 10000.0`
- `"missing-feedback"`: `actual_ms > 100.0` and `math.isinf(feedback_time_ms)`
- `"late-feedback"`: `actual_ms > 100.0` and finite `feedback_time_ms > deadline`
- `"unsafe-optimistic"`: `screen.optimistic and not screen.optimistic_safe`

`score = max(0, 100 - 30 * len(violations))` and `passed = not violations`. `check_budget(screen, budget_ms=None)` checks that `perceived_latency_ms(screen) <= budget` (defaulting to `BAND_BUDGET_MS[screen.target_band]`; explicit `budget_ms <= 0` raises `ValueError`) **and** feedback is timely (`actual_ms <= 100` or `feedback_time <= deadline`).

`recommend_technique(screen)` chooses the cheapest *additional* mitigation when a screen fails (returning `"none"` if `actual_ms <= 100` or it passes without exceeding the 10 s attention limit):

1. `"optimistic"` if `optimistic_safe and not optimistic`
2. `"skeleton"` if `not skeleton and actual_ms <= 1000.0`
3. `"prefetch"` if `not prefetched and prefetch_lead_ms > 0 and actual_ms - prefetch_lead_ms <= budget`
4. `"progress"` if `not progress`
5. `"prefetch"` if `not prefetched and prefetch_lead_ms > 0`, else `"progress"`.

`recommend_for_latency(actual_ms, *, optimistic_possible=False, prefetch_lead_ms=0.0)` mirrors this tree against the default `FLOW` budget (`1000.0` ms), preferring `"prefetch"` when `actual_ms > 10000.0` and `lead > 0`.

### Failure Modes & Edge Cases

- **NaN and negative durations:** `NaN` fails `< 0` comparisons if checked naively; always validate with `math.isfinite(v) and v >= 0` before band comparisons.
- **Screen input validation:** `Screen` rejects blank/whitespace `name`, negative or non-finite `actual_ms`, `first_feedback_ms`, and `prefetch_lead_ms` with `ValueError`.
- **Unsafe optimistic UI:** Must never lower `perceived_latency_ms` or satisfy `feedback_time_ms`, and must never be recommended by `recommend_technique` when `optimistic_safe=False`.
- **Empty audit:** `audit_screens([])` preserves order (empty tuple) and passes vacuously (`passed=True`, `failing_names=()`).

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 19-01
```

Open `work/19-01/latency.py` (Python stdlib only; `Band`, `BAND_BUDGET_MS`, `Screen`, `ScreenReport`, and `AuditReport` are provided) and implement:

```python
def classify_latency(ms: float) -> Band
def required_feedback(band_or_ms: Band | float) -> str
def feedback_deadline_ms(band_or_ms: Band | float) -> float
def perceived_latency_ms(screen: Screen) -> float
def feedback_time_ms(screen: Screen) -> float
def check_budget(screen: Screen, budget_ms: float | None = None) -> bool
def recommend_for_latency(
    actual_ms: float, *, optimistic_possible: bool = False, prefetch_lead_ms: float = 0.0
) -> str
def recommend_technique(screen: Screen) -> str
def evaluate_screen(screen: Screen) -> ScreenReport
def audit_screens(screens: list[Screen]) -> AuditReport
```

Run the automated test suite:

```bash
./learn test 19-01
./learn test 19-01 --solution
```

---

## 4. Further Reading

- Jakob Nielsen, *Response Times: The 3 Important Limits* (Nielsen Norman Group).
- Latency Numbers Every Programmer Should Know — [guides/latency-numbers.md](../../../guides/latency-numbers.md).
- web.dev, *Why Speed Matters* and *Perceived Performance* (Contentful Paint, skeleton screens, and optimistic updates).
- Jake Archibald, *Rendering Performance* & MDN *Optimistic UI* patterns.
