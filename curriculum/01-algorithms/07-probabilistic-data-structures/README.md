# Lesson 01-07: Probabilistic Data Structures: Bloom Filter, CMS & HLL

**Track:** `01-algorithms` | **Difficulty:** L3 (Systems Engineer) | **Language:** Python | **Est. Time:** 90 min

---

## 1. Why This Matters

Exact sets (`dict`/`HashSet`) and counters require $\Omega(N)$ RAM. At web and database scale—checking whether a key exists in 100 SSTables (RocksDB), detecting heavy-hitter IP addresses at 10M packets/sec, or counting unique daily visitors across billions of events (Redis `PFCOUNT`)—exact structures blow past memory budgets.

Probabilistic data structures trade a tiny, **mathematically bounded** error for **kilobytes instead of gigabytes** of memory, plus $O(1)$ updates and lock-free `merge()` across shards!

---

## 2. Core Mental Models

### 1. Bloom Filter (Membership with Zero False Negatives)
Given target items $n$ and false-positive rate $p$:
$$m = \left\lceil -\frac{n \ln p}{(\ln 2)^2} \right\rceil \text{ bits}, \qquad k = \max\!\left(1, \text{round}\!\left(\frac{m}{n} \ln 2\right)\right) \text{ hashes}$$
Using **Kirsch–Mitzenmacher double hashing**, derive all $k$ bit indices from two 64-bit digests $(h_1, h_2)$:
$$g_i(x) = (h_1(x) + i \cdot h_2(x)) \bmod m, \quad i = 0 \dots k-1$$
- If any bit is `0` → **definitely not present**.
- If all $k$ bits are `1` → **probably present** (false positive rate $\approx (1 - e^{-kn/m})^k$).

### 2. Count-Min Sketch (Frequency Estimation)
A $d \times w$ integer matrix where $w = \lceil e / \varepsilon \rceil$ and $d = \lceil \ln(1 / \delta) \rceil$:
- **Standard `add(x, c)`:** add `c` to `table[row][h_row(x) % w]` for all `row` in `0..d-1`.
- **`estimate(x)`:** return `min(table[row][h_row(x) % w])`. Never underestimates!
- **Conservative Update (`conservative=True`):** compute `new_est = min_current + c`; only raise each cell to `max(cell, new_est)`—dramatically cutting collision overestimation on skewed streams!

### 3. HyperLogLog (Cardinality in ~1.5 KB)
Allocate $m = 2^p$ registers ($p \in [4, 16]$):
- Hash item to 64 bits: top $p$ bits pick register `idx`; count leading zeros + 1 ($\rho \ge 1$) in the remaining $64 - p$ bits; store `registers[idx] = max(registers[idx], rho)`.
- Raw harmonic-mean estimate: $E = \alpha_m m^2 \left(\sum_{j=0}^{m-1} 2^{-M[j]}\right)^{-1}$, with **LinearCounting** ($m \ln(m / V)$) when $E \le \frac{5}{2}m$ and $V > 0$ zero registers exist.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 01-07
```

Open `work/01-07/probabilistic.py` and implement:
1. `BloomFilter(expected_items, fp_rate=0.01)` — `add`, `__contains__`, `bit_size`, `num_hashes`, `estimated_fp_rate()`.
2. `CountMinSketch(epsilon=0.01, delta=0.01, conservative=False)` — `add`, `estimate`, `merge(other)`.
3. `HyperLogLog(precision=10)` — `add`, `count()`, `merge(other)`.

Run the automated test suite:
```bash
./learn test 01-07
```

---

## 4. Further Reading
- Burton H. Bloom, *Space/Time Trade-offs in Hash Coding with Allowable Errors* (CACM, 1970)
- Cormode & Muthukrishnan, *An Improved Data Stream Summary: The Count-Min Sketch* (2005)
- Flajolet et al., *HyperLogLog: the analysis of a near-optimal cardinality estimation algorithm* (2007)
