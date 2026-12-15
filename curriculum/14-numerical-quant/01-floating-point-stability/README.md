# Lesson 14-01: Floating-Point Survival Guide: Log-Sum-Exp & Softmax Stability

**Track:** `14-numerical-quant` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 60 min

---

## 1. Why This Matters

Naive floating-point formulas silently destroy ML training runs and production metrics:
- `math.exp(1000)` raises `OverflowError` (`inf / inf = nan` in naive Softmax!).
- `math.log(sum(math.exp(x)))` underflows to `-inf` on small logits like `[-1000, -1001]`.
- Naive one-pass variance $\frac{1}{N}\sum x_i^2 - \bar{x}^2$ suffers **catastrophic cancellation** when values have a large offset (e.g. timestamps `1e9 + [1, 2, 3]`)—producing *negative* variance!
- Summing many small increments onto a large accumulator loses precision (`1e8 + 1e-8 == 1e8` in IEEE-754 `float64`).

Every Transformer, log-likelihood loss, and streaming observability aggregator depends on numerically stable reformulations of these exact primitives.

---

## 2. Core Mental Model

### IEEE-754 Binary64 Layout
A Python `float` is a 64-bit IEEE-754 double:
`[1 sign bit][11 exponent bits (bias 1023)][52 mantissa bits]`, representing $(-1)^s \cdot (1.\text{mantissa})_2 \cdot 2^{\text{exp}-1023}$ (for normals). Only 53 bits (~15–17 decimal digits) of significand precision exist.

### Kahan Compensated Summation & Welford Online Variance
- **Kahan summation** tracks a running error compensation term `c` capturing the low-order bits dropped by each addition, reducing $O(N \varepsilon)$ error growth to $O(\varepsilon)$.
- **Welford's algorithm** updates `mean` and `M2` incrementally using deviations `(x - mean)`, completely avoiding $\sum x^2 - (\sum x)^2 / N$ cancellation. **Chan's parallel merge** combines two `WelfordStats` objects in $O(1)$!

### The Log-Sum-Exp (LSE) & Softmax Shift Trick
Because shifting all logits by $m = \max_i x_i$ cancels out in ratios:
$$\text{LSE}(x) = m + \log \sum_i \exp(x_i - m)$$
$$\text{softmax}(x)_i = \frac{\exp(x_i - m)}{\sum_j \exp(x_j - m)}, \qquad \log \text{softmax}(x)_i = x_i - \text{LSE}(x)$$
Now every exponent argument satisfies $x_i - m \le 0$, so $\exp(x_i - m) \in [0, 1]$: **zero overflow, and at least one term equals $1$ (no underflow to zero)!**

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 14-01
```

Open `work/14-01/numerical.py` and implement:
1. `ieee754_parts(x: float) -> tuple[int, int, int]` — `(sign, exponent, mantissa)` bits of binary64
2. `kahan_sum(values: Iterable[float]) -> float`
3. `WelfordStats` — `update(x)`, `variance(ddof=0)`, `stddev(ddof=0)`, `merge(other)`
4. `log_sum_exp(xs: Sequence[float]) -> float`
5. `stable_softmax(logits: Sequence[float]) -> list[float]`
6. `stable_log_softmax(logits: Sequence[float]) -> list[float]`
7. `cross_entropy_loss(logits: Sequence[float], target_idx: int) -> float`

Run the automated test suite:
```bash
./learn test 14-01
```

---

## 4. Further Reading
- David Goldberg, [*What Every Computer Scientist Should Know About Floating-Point Arithmetic*](https://docs.oracle.com/cd/E19957-01/806-3568/ncg_goldberg.html) (ACM Computing Surveys, 1991)
- Tony F. Chan, Gene H. Golub, Randall J. LeVeque, *Updating Formulae and a Pairwise Algorithm for Computing Sample Variances* (1979)
