# Lesson 14-01: Floating-Point Survival Guide: Log-Sum-Exp & Softmax Stability

**Track:** `14-numerical-quant` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 60 min

---

## 1. Why This Matters

Floating-point bugs rarely announce themselves with clean exceptions—they quietly corrupt model training runs, financial risk metrics, and observability dashboards with `NaN`, `inf`, or subtly wrong numbers. In IEEE-754 `float64`, `math.exp(710)` overflows to `OverflowError` (or `inf` in NumPy/C), turning a naive `softmax` on logits `[1000, 1001, 1002]` into `inf / inf = nan`. Conversely, logits `[-1000, -1001]` underflow `exp(x)` to `0.0`, producing `0 / 0 = nan` or `-inf` log-probabilities in cross-entropy loss.

Textbook statistics formulas fail just as quietly on real telemetry. Computing variance in one pass via $\frac{1}{N}\sum x_i^2 - \bar{x}^2$ on Unix timestamps (`1.7e9 + [1, 2, 3]`) squares $10^9$ into $10^{18}$—exceeding `float64`'s 53-bit significand—and subtracts two nearly identical giant sums via **catastrophic cancellation**, frequently returning a *negative* variance! Meanwhile, accumulating tiny updates into a large counter (`1e8 + 1e-8`) drops the update completely through **absorption**.

Every Transformer attention block, numerical integrator, and streaming metrics aggregator rests on the exact primitives you build in this lesson: binary64 bit inspection, Kahan compensated summation, Welford's online variance with Chan's parallel merge, and Log-Sum-Exp stabilization.

---

## 2. Core Mental Model

### 2.1 IEEE-754 Binary64 Layout & Absorption

A Python `float` is an IEEE-754 **binary64** double stored in 64 bits:

```text
  ┌───┬─────────────┬──────────────────────────────────────────────────────┐
  │ s │  exponent   │                       mantissa                       │
  │ 1 │   11 bits   │                       52 bits                        │
  └───┴─────────────┴──────────────────────────────────────────────────────┘
   63   62       52   51                                                0
```

For normal numbers (`0 < exp < 2047`), the value is $(-1)^s \cdot (1.\text{mantissa})_2 \cdot 2^{\text{exp}-1023}$, providing **53 bits** ($\approx 15\text{–}17$ decimal digits) of precision and machine epsilon $\varepsilon = 2^{-52} \approx 2.22 \times 10^{-16}$.

| Value | `(sign, exp, mantissa)` | Interpretation |
|---|---|---|
| `0.0` / `-0.0` | `(0, 0, 0)` / `(1, 0, 0)` | Signed zero (`exp == 0, mantissa == 0`) |
| `1.0` | `(0, 1023, 0)` | $+1.0_2 \times 2^{1023 - 1023}$ |
| `-2.5` | `(1, 1024, 1 << 50)` | $-1.01_2 \times 2^{1024 - 1023} = -1.25 \times 2$ |
| `+inf` | `(0, 2047, 0)` | Infinity (`exp == 2047, mantissa == 0`; `NaN` has `mantissa != 0`) |

Because the spacing between adjacent floats (**ULP**) doubles at each power of 2, `1e8 + 1e-8 == 1e8` in `float64`: `1e-8` is smaller than half an ULP at `1e8` ($\approx 1.49 \times 10^{-8}$), so it is completely **absorbed**.

### 2.2 Kahan Compensated Summation

**Kahan summation** tracks a running rounding-error compensation `c` that recovers the low-order bits lost during each addition:

```python
total = 0.0
c = 0.0
for x in values:
    y = x - c           # add back the rounding error from the previous step
    t = total + y       # high-order sum; low bits of y may be lost
    c = (t - total) - y # algebraically 0, but in float64 captures -(lost low bits)!
    total = t
```

Trace `[1e8, 1e-8, 1e-8]`: after `total = 1e8`, adding `y = 1e-8` gives `t = 1e8`, so `(t - total) - y = 0 - 1e-8 = -1e-8`. On the next step, `y = 1e-8 - (-1e-8) = 2e-8`, which *crosses* the half-ULP threshold and advances `total`! Error grows as $O(\varepsilon)$ rather than $O(N \varepsilon)$.

### 2.3 Catastrophic Cancellation, Welford's Algorithm & Chan's Merge

Why does $\frac{1}{N}\sum x_i^2 - \bar{x}^2$ blow up on `[1e9 + 1, 1e9 + 2, 1e9 + 3, 1e9 + 4]`? Because $(10^9 + 1)^2 \approx 10^{18} + 2 \times 10^9 + 1$: the `1` sits 60 bits below $10^{18}$ and vanishes beyond 53-bit precision!

**Welford's online algorithm** keeps all updates centered around the running mean, so deviations stay $O(1)$ instead of $O(10^9)$:

```text
  count += 1
  delta  = x - mean              # residual BEFORE updating mean
  mean  += delta / count
  delta2 = x - mean              # residual AFTER updating mean
  m2    += delta * delta2        # exact sum of squared deviations Σ(x_i - mean)^2
```

Then `variance(ddof) = m2 / (count - ddof)` (`ddof=0` for population, `ddof=1` for sample). To aggregate across parallel workers in $O(1)$ without touching raw samples, **Chan's formula** merges `(n_A, mean_A, M2_A)` and `(n_B, mean_B, M2_B)`:
$$n = n_A + n_B, \quad \delta = \mu_B - \mu_A, \quad \mu = \mu_A + \delta \frac{n_B}{n}, \quad M_2 = M_{2,A} + M_{2,B} + \delta^2 \frac{n_A n_B}{n}$$

### 2.4 Log-Sum-Exp, Softmax & Cross-Entropy Stabilization

Factoring out $m = \max_i x_i$ leaves every exponent non-positive ($x_i - m \le 0$):

$$\text{LSE}(x) = m + \log \sum_i \exp(x_i - m)$$
$$\text{softmax}(x)_i = \frac{\exp(x_i - m)}{\sum_j \exp(x_j - m)}, \qquad \log \text{softmax}(x)_i = x_i - \text{LSE}(x)$$

Consider `[1000.0, 1001.0, 1002.0]`: shifting by $m = 1002.0$ gives `[-2.0, -1.0, 0.0]`, so `exp(x_i - m)` lies cleanly in `(0, 1]` with at least one term equal to $\exp(0) = 1.0$—eliminating both overflow and `0/0` underflow! Crucially, `stable_log_softmax` computes `x_i - LSE(x)` **directly** rather than taking `math.log(p_i)`: on `[0.0, -1000.0]`, `softmax[1]` underflows to `0.0`, whose `log` would become `-inf`, whereas `x_1 - LSE(x)` preserves the exact `-1000.0` needed for `cross_entropy_loss`.

### 2.5 Failure Modes & Edge Cases

- **`inf` in `log_sum_exp`:** On `[float("-inf"), float("-inf")]` or `[1.0, float("inf")]`, `m` is `±inf`, and computing `x - m` yields `inf - inf = nan`! Always check `if math.isinf(m): return m` before subtracting. (Meanwhile, `[float("-inf"), 0.0]` has finite `m = 0.0`, `exp(-inf) = 0.0`, and cleanly returns `0.0`.)
- **Empty inputs & invalid targets:** `log_sum_exp`, `stable_softmax`, `stable_log_softmax`, and `cross_entropy_loss` must raise `ValueError` on empty sequences; `cross_entropy_loss` must raise `IndexError` on out-of-range `target_idx`.
- **Insufficient samples in `WelfordStats`:** Calling `variance(ddof)` or `stddev(ddof)` when `count <= ddof` (e.g., empty stats or single item with `ddof=1`) must raise `ValueError`.
- **Empty shard in `merge`:** Merging with an empty `WelfordStats` (`count == 0`) must avoid `0 / 0` division and return a fresh copy without mutating `self` or `other`.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 14-01
```

Open `work/14-01/numerical.py` and implement in pure stdlib Python:

1. `ieee754_parts(x: float) -> tuple[int, int, int]` — pack `x` as IEEE-754 big-endian double (`struct.pack(">d", x)`) and unpack `(sign, exponent, mantissa)` bit fields (`1`, `11`, `52` bits).
2. `kahan_sum(values: Iterable[float]) -> float` — compensated summation keeping rounding error $O(\varepsilon)$ across absorbed terms.
3. `WelfordStats` — maintain `count: int`, `mean: float`, `_m2: float` and implement `update(x: float) -> None`, `variance(ddof: int = 0) -> float`, `stddev(ddof: int = 0) -> float`, and `merge(other: WelfordStats) -> WelfordStats` (via Chan's parallel formula, non-mutating).
4. `log_sum_exp(xs: Sequence[float]) -> float` — max-shifted `LSE(xs)` handling `±inf` cleanly and raising `ValueError` on empty input.
5. `stable_softmax(logits: Sequence[float]) -> list[float]` — max-shifted probabilities summing to `1.0` without overflow or `0/0` underflow.
6. `stable_log_softmax(logits: Sequence[float]) -> list[float]` — `[x - lse for x in logits]` directly from `log_sum_exp` without underflowing tiny probabilities to `-inf`.
7. `cross_entropy_loss(logits: Sequence[float], target_idx: int) -> float` — return `-stable_log_softmax(logits)[target_idx]` stably, raising `IndexError` on invalid `target_idx`.

Run the automated test suite:
```bash
./learn test 14-01
```

---

## 4. Further Reading

- [Paper Distillation: What Every Computer Scientist Should Know About Floating-Point Arithmetic](../../../papers/floating-point-arithmetic.md) — Goldberg's classic survey distilled.
- David Goldberg, [*What Every Computer Scientist Should Know About Floating-Point Arithmetic*](https://docs.oracle.com/cd/E19957-01/806-3568/ncg_goldberg.html) (ACM Computing Surveys, 1991).
- Tony F. Chan, Gene H. Golub & Randall J. LeVeque, *Updating Formulae and a Pairwise Algorithm for Computing Sample Variances* (Stanford CS-TR-79-773, 1979) — parallel variance merge.
- William Kahan, *Pracniques: Further Remarks on Reducing Truncation Errors* (CACM, 1965) — compensated summation.
