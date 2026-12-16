# Lesson 01-07: Probabilistic Data Structures: Bloom Filter, CMS & HLL

**Track:** `01-algorithms` | **Difficulty:** L3 (Systems Engineer) | **Language:** Python | **Est. Time:** 90 min

---

## 1. Why This Matters

Exact data structures (`set`, `dict`, `len(set(...))`) require $\Omega(N)$ memory to store every distinct key seen in a stream. At infrastructure scale, that budget breaks immediately: RocksDB and Cassandra check whether a key might exist across dozens of immutable SSTable files on every read without loading gigabytes of keys into RAM; network telemetry systems detect DDoS heavy-hitter IP addresses across 10M packets/second; and analytics engines (Redis `PFCOUNT`, BigQuery, Druid) count unique daily visitors across billions of events.

Probabilistic sketches trade a small, **mathematically bounded** error for **kilobytes instead of gigabytes** of memory, $O(1)$ per-event updates, and lock-free distributed `merge()` across shards without ever shuffling raw keys over the network.

| Structure | Question Answered | Error Guarantee | Memory for 10M Items | Merge Operation |
|---|---|---|---|---|
| **Bloom Filter** | "Is $x$ in set $S$?" | Zero false negatives; FP rate $\approx p$ | ~11.4 MB at $p=1\%$ | Bitwise `OR` |
| **Count-Min Sketch** | "How frequent is $x$?" | Never underestimates; $\hat{f}(x) \le f(x) + \varepsilon N$ w.p. $1-\delta$ | ~10–100 KB | Element-wise `+` |
| **HyperLogLog** | "How many distinct items?" | Standard error $\approx 1.04 / \sqrt{m}$ | ~1.5 KB ($p=11$–$12$) | Element-wise `max` |

---

## 2. Core Mental Model

### 2.1 Bloom Filter & Double Hashing

Given `expected_items` $n$ and target false-positive probability $p \in (0, 1)$, optimal bit-array length $m$ and hash count $k$ minimize false positives for fixed memory:

$$m = \left\lceil -\frac{n \ln p}{(\ln 2)^2} \right\rceil \text{ bits}, \qquad k = \max\!\left(1, \operatorname{round}\!\left(\frac{m}{n} \ln 2\right)\right) \text{ hashes}$$

For $n = 1{,}000{,}000$ and $p = 0.01$, $m \approx 9.585\text{M bits}$ (~9.6 bits per item, under 1.2 MiB) and $k = 7$.

Computing 7 independent cryptographic hashes per lookup is slow. By the **Kirsch–Mitzenmacher theorem**, two independent 64-bit digests $(h_1, h_2)$ yield $k$ indices with asymptotically identical false-positive rates:

$$g_i(x) = (h_1(x) + i \cdot h_2(x)) \bmod m, \quad i = 0, 1, \dots, k - 1$$

(Ensure $h_2(x)$ is non-zero—or odd—so $i \cdot h_2(x)$ does not collapse to a single bit when $h_2 \bmod m = 0$.)

- `add(x)`: set bit $g_i(x)$ to `1` for all $i \in [0, k)$.
- `x in bf`: if **any** bit $g_i(x)$ is `0`, `x` was **definitely never inserted** (zero false negatives). If all $k$ bits are `1`, `x` is **probably present**.
- `estimated_fp_rate()`: after $n_{\text{ins}}$ insertions, the fraction of `0` bits is roughly $e^{-k n_{\text{ins}} / m}$, so the theoretical false-positive probability is $(1 - e^{-k n_{\text{ins}} / m})^k$ (returning `0.0` when $n_{\text{ins}} = 0$).

### 2.2 Count-Min Sketch & Conservative Update

A Count-Min Sketch (CMS) maintains a $d \times w$ matrix of non-negative integer counters, sized from error tolerance $\varepsilon$ and failure probability $\delta$:

$$w = \left\lceil \frac{e}{\varepsilon} \right\rceil, \qquad d = \left\lceil \ln\!\left(\frac{1}{\delta}\right) \right\rceil$$

Each row $r \in [0, d)$ uses an independent hash function $h_r(x) \bmod w$.

- **Standard `add(x, count)`:** add `count` to `table[r][h_r(x) % w]` in every row `r`.
- **`estimate(x)`:** return $\min_r \text{table}[r][h_r(x) \bmod w]$. Because counters only increase on collisions, `estimate(x)` **never underestimates** the true count $f(x)$, and taking the minimum across $d$ independent rows bounds overestimation to $\varepsilon N$ with probability at least $1 - \delta$.
- **Conservative Update (`conservative=True`):** On skewed (Zipfian) streams, heavy hitters inflate every cell they touch, polluting tail items. Instead of blindly adding `count` to all $d$ rows, compute the new ceiling from the current minimum estimate and only raise cells below it:

```text
current cells for x:  [ 12,  5,  9,  7 ]   -> min_est = 5
add(x, count=3):      new_est = 5 + 3 = 8
standard update:      [ 15,  8, 12, 10 ]   (inflated rows 0, 2, 3 unnecessarily)
conservative update:  [ 12,  8,  9,  8 ]   (only raises cells < 8!)
```

Conservative update strictly preserves `estimate(x) >= true_count(x)` while cutting collision noise dramatically on unseen or tail keys. Note the trade-off: standard sketches merge losslessly by summing matrices (`table_a + table_b`), whereas conservative-update sketches lose exact linearity across independently updated shards (though element-wise `+` still produces a valid upper bound).

### 2.3 HyperLogLog & Small-Range Correction

HyperLogLog estimates the number of distinct elements in a stream using $m = 2^p$ tiny registers (`precision` $p \in [4, 16]$), each storing only the maximum run of leading zeros seen so far (fits in 1 byte per register).

1. Hash `item` to a deterministic 64-bit integer $h$.
2. Use the top $p$ bits as register index `idx = h >> (64 - p)`.
3. In the remaining $64 - p$ bits, count leading zeros $+ 1$ ($\rho \in [1, 65 - p]$) and update `registers[idx] = max(registers[idx], rho)`.
4. Compute the bias-corrected **harmonic mean** over all $m$ registers:

$$E = \alpha_m \, m^2 \left(\sum_{j=0}^{m-1} 2^{-M[j]}\right)^{-1}$$

where $\alpha_{16} = 0.673$, $\alpha_{32} = 0.697$, $\alpha_{64} = 0.709$, and $\alpha_m = \frac{0.7213}{1 + 1.079 / m}$ for $m \ge 128$. Using the harmonic mean rather than the arithmetic mean stops a single lucky 20-zero hash from blowing up the entire estimate.

5. **Small-range correction (LinearCounting):** When the stream is small relative to $m$ (specifically $E \le \frac{5}{2}m$) and $V > 0$ registers are still `0`, `registers` behave like a balls-and-bins bitmap; switch to $E^* = m \ln(m / V)$ (returning `0.0` when all registers are `0`).
6. **Merging:** Two HLLs with the same `precision` combine via `merged[j] = max(a[j], b[j])`—exact idempotent set union!

### Failure Modes & Edge Cases

- **Never use Python's built-in `hash()` for sketching:** `PYTHONHASHSEED` randomizes `hash()` across interpreter runs, breaking reproducibility and making distributed `merge()` impossible if sketches are built in separate processes. Always derive deterministic 64-bit digests from `hashlib.blake2b` or `hashlib.sha256` over a canonical encoding of `item`.
- **Overfilling a Bloom filter:** Inserting far beyond `expected_items` drives `estimated_fp_rate()` rapidly toward `1.0`; size $m$ for peak cardinality.
- **Invalid arguments & non-mutating merges:** Raise `ValueError` on `expected_items <= 0`, `fp_rate` outside `(0, 1)`, `epsilon` or `delta` outside `(0, 1)`, negative `count` in `CMS.add`, `precision` outside `[4, 16]`, or `merge()` across mismatched dimensions (`width`/`depth` or `precision`). Neither `self` nor `other` may be mutated by `merge()`.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 01-07
```

Open `work/01-07/probabilistic.py` and implement:

1. `BloomFilter(expected_items, fp_rate=0.01)`:
   - Validate `expected_items > 0` and `0 < fp_rate < 1` (`ValueError`).
   - Properties `bit_size -> int` ($m$) and `num_hashes -> int` ($k$).
   - `add(item) -> None`, `__contains__(item) -> bool`, and `estimated_fp_rate() -> float` (`0.0` when empty).
2. `CountMinSketch(epsilon=0.01, delta=0.01, conservative=False)`:
   - Validate `0 < epsilon < 1` and `0 < delta < 1`.
   - Properties `width -> int` ($\lceil e/\varepsilon \rceil$) and `depth -> int` ($\lceil \ln(1/\delta) \rceil$).
   - `add(item, count=1) -> None` (raise `ValueError` if `count < 0`), `estimate(item) -> int`, and non-mutating `merge(other) -> CountMinSketch` (raise `ValueError` if dimensions differ).
3. `HyperLogLog(precision=10)`:
   - Validate `4 <= precision <= 16`.
   - Property `precision -> int`.
   - `add(item) -> None`, `count() -> float` (with LinearCounting small-range correction, `0.0` when empty), and non-mutating `merge(other) -> HyperLogLog` (raise `ValueError` if precisions differ).

Run the automated test suite:
```bash
./learn test 01-07
```

---

## 4. Further Reading

- [`../../../papers/lsm-tree.md`](../../../papers/lsm-tree.md) — how RocksDB and LevelDB use per-SSTable Bloom filters to avoid wasted disk seeks.
- Burton H. Bloom, *Space/Time Trade-offs in Hash Coding with Allowable Errors* (CACM, 1970).
- Adam Kirsch & Michael Mitzenmacher, *Less Hashing, Same Performance: Building a Better Bloom Filter* (2006) — proof of double hashing.
- Graham Cormode & S. Muthukrishnan, *An Improved Data Stream Summary: The Count-Min Sketch and its Applications* (Journal of Algorithms, 2005); Cristian Estan & George Varghese (SIGCOMM 2002) for conservative update.
- Philippe Flajolet, Éric Fusy, Olivier Gandouet & Frédéric Meunier, *HyperLogLog: the analysis of a near-optimal cardinality estimation algorithm* (DMTCS, 2007).
