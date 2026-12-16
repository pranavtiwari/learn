# Hints for 01-07: Probabilistic Data Structures

## Level 1 — Stable 64-Bit Hashing Across Processes
Python's built-in `hash()` is salted per process and negative-capable. Use `hashlib.sha256` on a canonical byte representation (`str(item).encode("utf-8")` or type-tagged bytes) to extract two independent 64-bit unsigned integers:
```python
digest = hashlib.sha256(key_bytes).digest()
h1 = int.from_bytes(digest[:8], "big")
h2 = int.from_bytes(digest[8:16], "big") | 1  # odd, non-zero stride (avoids zero-step cycles; coprime when m is a power of 2)
```

## Level 2 — Count-Min Sketch Conservative Update & Merge
For `conservative=True` (Estan–Varghese update):
1. First find all $d$ bucket indices `cols = [(h1 + r * h2) % w for r in range(d)]`.
2. Compute `target = min(table[r][cols[r]] for r in range(d)) + count`.
3. Update each cell only if needed: `table[r][cols[r]] = max(table[r][cols[r]], target)`.
For `merge(other)`: verify `self.width == other.width and self.depth == other.depth`, then add matrices element-wise (note: `merge` on CMS returns a new merged sketch or updates cleanly—check the signature in `probabilistic.py`).

## Level 3 — HyperLogLog Constants & Edge Cases
For $m = 2^p$:
- $\alpha_{16} = 0.673$, $\alpha_{32} = 0.697$, $\alpha_{64} = 0.709$, and $\alpha_m = \frac{0.7213}{1 + 1.079 / m}$ for $m \ge 128$.
- Split the 64-bit hash `x`:
  - `idx = x >> (64 - p)`
  - `w = x & ((1 << (64 - p)) - 1)`
  - If `w == 0`: `rho = (64 - p) + 1`, else `rho = ((64 - p) - w.bit_length()) + 1`.
- Small-range LinearCounting: if `raw <= 2.5 * m` and `zeros = registers.count(0) > 0`, return `m * math.log(m / zeros)`.
