# Paper Distillation: *What Every Computer Scientist Should Know About Floating-Point Arithmetic*

**Author:** David Goldberg (*ACM Computing Surveys*, 1991) | **Difficulty:** L2 (Builder)  
**Paired Lessons:** [`14-01`](../curriculum/14-numerical-quant/01-floating-point-stability/README.md), [`09-01`](../curriculum/09-ai-systems/01-autograd-from-scratch/README.md)

---

## 1. The Core Problem

Real numbers are infinite, but hardware floats (`float64`, `float32`, `bfloat16`) fit in 64, 32, or 16 bits. Because spacing between representable floats doubles with every power of 2, **floating-point arithmetic is not associative** (`(a + b) + c != a + (b + c)`), and seemingly innocent algebra (`softmax`, variance, `0.1 + 0.2`) can silently produce `NaN`, `inf`, or complete garbage.

---

## 2. Key Mechanisms & Trade-offs

- **IEEE-754 Representation:** $(-1)^s \times (1.\text{mantissa}) \times 2^{e - \text{bias}}$.
  - `float64`: 53 bits of significand (~15–17 decimal digits); max $\approx 1.8 \times 10^{308}$.
  - `float32`: 24 bits (~7 digits); max $\approx 3.4 \times 10^{38}$ — `exp(89)` overflows to `inf`!
  - `bfloat16`: same exponent range as `float32`, only **7 mantissa bits** (~2–3 decimal digits) — precision loss happens fast!
- **Catastrophic Cancellation:**
  - Subtracting two nearly equal numbers cancels leading significant digits, leaving only amplified rounding noise (e.g., naive textbook variance $\frac{1}{n}\sum x_i^2 - \bar{x}^2$ can actually produce a **negative** variance!).
- **Core Stabilization Patterns:**
  - **Kahan / Neumaier Summation:** Carry a running error-compensation term to keep `float32` sums accurate across millions of elements.
  - **Welford's Online Algorithm:** Compute mean and variance in one pass without squaring large offsets.
  - **Log-Sum-Exp Trick:** Shift logits by $m = \max_i x_i$ before exponentiating:
    $$\text{softmax}(x)_i = \frac{e^{x_i - m}}{\sum_j e^{x_j - m}}$$
    Every exponent is $\le 0$, preventing overflow and guaranteeing at least one term is $e^0 = 1$ (preventing `0 / 0 = NaN`).

---

## 3. Production Failure Modes & Subtle Gotchas

- **Money in Floats:** `0.1 + 0.2 != 0.3` in binary IEEE-754 — always store currency in integer minor units (cents) or exact decimals.
- **Direct Equality (`a == b`):** Compare computed floats using combined relative + absolute tolerance (`math.isclose`), never raw `==`.
- **Silent `NaN` Propagation in ML:** A single unshifted `exp(1000)` in `float32` turns an entire gradient tensor into `NaN` within one training step.

---

## 4. Engineer's Takeaway
> Algebraic identities on real numbers do not hold in IEEE-754: avoid subtracting nearly equal values, shift exponentials with max-subtraction, and accumulate sums carefully.
