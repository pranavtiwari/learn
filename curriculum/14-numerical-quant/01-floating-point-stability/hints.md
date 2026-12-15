# Hints for 14-01: Floating-Point Survival Guide

## Level 1 — IEEE-754 Unpacking & Kahan Summation
For `ieee754_parts(x)`:
`bits = struct.unpack(">Q", struct.pack(">d", x))[0]`
- `sign = (bits >> 63) & 0x1`
- `exponent = (bits >> 52) & 0x7FF`
- `mantissa = bits & ((1 << 52) - 1)`

For `kahan_sum(values)`:
```python
total = 0.0
c = 0.0
for x in values:
    y = x - c
    t = total + y
    c = (t - total) - y
    total = t
return total
```

## Level 2 — Welford's Online Variance & Chan's Merge
In `WelfordStats.update(x)`:
```python
self.count += 1
delta = x - self.mean
self.mean += delta / self.count
delta2 = x - self.mean
self._m2 += delta * delta2
```
In `merge(other)` (when both `self.count > 0` and `other.count > 0`):
- `n = self.count + other.count`
- `delta = other.mean - self.mean`
- `merged_mean = self.mean + delta * (other.count / n)`
- `merged_m2 = self._m2 + other._m2 + (delta ** 2) * (self.count * other.count / n)`

## Level 3 — Edge Cases in `log_sum_exp` and `stable_log_softmax`
In `log_sum_exp(xs)`:
- Raise `ValueError` if `xs` is empty.
- `m = max(xs)`
- If `math.isinf(m)`: return `m` (both `+inf` and `-inf`, avoiding `inf - inf == nan`!).
- Otherwise return `m + math.log(sum(math.exp(x - m) for x in xs))`.

In `stable_log_softmax(logits)`:
- Compute `lse = log_sum_exp(logits)` and return `[x - lse for x in logits]`. Never compute `math.log(p)` on `stable_softmax(logits)`—that loses precision and turns tiny probabilities like `exp(-1000)` into `-inf` instead of `-1000.0`!
