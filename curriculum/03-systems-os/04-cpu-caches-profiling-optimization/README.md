# Lesson 03-04: CPU Caches, Profiling & 10x Performance Optimization

**Track:** `03-systems-os` | **Difficulty:** L3 (Systems Engineer) | **Language:** Rust | **Est. Time:** 90 min

> Reference: `../01-bits-memory-binary-serialization/README.md` for memory layout; Track 01-01 for algorithm-growth basics.

---

## 1. Why This Matters

A modern CPU core can execute an instruction in ~1 cycle but needs ~100–300 cycles to fetch from DRAM. The gap is hidden by the cache hierarchy — *if* your access pattern cooperates. Likewise, a mispredicted branch flushes ~15–20 cycles of pipeline work, and each heap allocation costs far more than the bytes it returns. The fastest kernel is rarely the cleverest algorithm; it is the one whose data fits in cache lines, whose branches don't flip, and which allocates once instead of ten thousand times.

This lab makes those costs *measurable without a stopwatch*: every kernel runs against deterministic counters (loads, stores, simulated cache hits/misses on a 64-line direct-mapped cache, branches, mispredicts, comparisons, allocations). No wall-clock assertion appears in any test — budgets are ratios between naive and optimized counters, so results are identical on every machine.

---

## 2. Core Mental Model

### 2.1 Cache lines & spatial locality

Memory is fetched in 64-byte lines, not individual `f64`s. A sequential scan of 8 doubles loads one line and hits 7 times; a stride-`n` scan (column access in row-major order) touches a *new* line for every element and evicts constantly:

```text
row-major 32x32 f64 matrix, 64B lines = 8 doubles/line
column walk (j fixed, i varies): each step jumps 256B One line per load, all misses
blocked walk   (8x8 tiles):      tile fits in cache, lines reused across tile -> hits
```

The simulated cache in this lesson is direct-mapped with 64 slots: line `L` lives in slot `L % 64`; a touch hits iff the slot already holds `L`. Kernels `touch` a line on every counted load/store, so the counters are a faithful *proxy*: blocked kernels genuinely touch lines in a more local order and miss proportionally less (32×32 matmul: expect blocked misses < naive misses / 3).

### 2.2 Blocking (tiling)

Reorder loops so a tile of operands is loaded once and reused from cache while hot:

```text
naive matmul:   for i, for j, for k        B[k*n+j] strides down columns: thrash
blocked matmul: for ii, jj, kk tiles
                  for i in tile, for k in tile, for j in tile
                A-tile and B-tile stay resident across the inner loops
```

Blocking changes *order*, not arithmetic: results must match the naive kernel element-for-element (within float tolerance; accumulation order differs by tile, so tests use a tolerance, and the naive/blocked pair itself is the differential oracle).

### 2.3 Branch misprediction → branchless

A predictor bets on the previous outcome. Data alternating clamped/unclamped flips that bet every element:

```text
naive:      if v < lo {lo} else if v > hi {hi} else {v}   branches++, flips = mispredicts
branchless: v.clamp(lo, hi)                                branches += 0, same result
```

`clamp` compiles to `min`/`max`-style selection with no data-dependent branch. The naive counter models a last-outcome predictor: a mispredict is counted when the clamped-or-not outcome differs from the previous element's.

### 2.4 Allocation count → arena

`Vec<Vec<_>>` pays one allocation per row (plus growth reallocations). An **arena** (bump allocator) preallocates one big buffer and hands out contiguous slices by advancing a cursor — allocation becomes O(1) pointer arithmetic, and all rows share one cache-friendly (here, counter-friendly) home. Counters make the trade visible: naive `allocations == n`, arena `allocations == 1`, identical stores and values.

### 2.5 Hash join vs nested loop

Nested-loop join is `|L|×|R|` comparisons. Building a hash index on the right side once, then probing per left row, costs `|R|` inserts + `|L|` probes. Output order is defined identically for both: left rows in order, matching right values in insertion order — so results must be *exactly* equal, not just set-equal.

Edge cases: `n == 0` matrices return empty; `block == 0` behaves as `1`; `block > n` is one tile; `lo == hi` clamps everything to that value; duplicate join keys fan out to every match.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 03-04
```

Open `work/03-04/src/lib.rs` and implement this exact public API:

1. **`Counters`** — fields `loads, stores, cache_hits, cache_misses, branches, branch_mispredicts, comparisons, allocations, allocated_bytes` (all `u64`); `new()`, `accesses()` (= loads + stores), `cache_hit_rate()` (0.0 when no touches).
2. **`matmul_naive(a, b, n, counters) -> Vec<f64>`** — `C = A·B`, row-major `n×n` (panics if slice lengths are not `n*n`); `i,j,k` order; one output allocation counted. **`matmul_blocked(a, b, n, block, counters)`** — tiled `ii,jj,kk` then `i,k,j`; `block == 0` treated as 1.
3. **`column_sums_naive(a, rows, cols, counters) -> Vec<f64>`** — one sum per column, `j`-outer/`i`-inner (strided). **`column_sums_blocked(..., block, ...)`** — tiled over `(i, j)` tiles.
4. **`sum_clamped_naive(data, lo, hi, counters) -> i64`** — explicit if/else clamp; `branches += 1` per element, `comparisons` per evaluated comparison, mispredict when the clamped outcome flips vs the previous element. **`sum_clamped_branchless(...)`** — same sum via `clamp`; `branches` and `branch_mispredicts` untouched, one comparison counted per element. (Requires `lo <= hi`.)
5. **`hash_join_naive(left, right, counters) -> Vec<(u64,u64,u64)>`** — nested loop, one comparison per pair. **`hash_join_indexed(...)`** — `HashMap` build on right, one comparison (probe) per left row; identical output order to naive.
6. **`Arena`** — `new(capacity)`, `alloc(n) -> Option<(start, len)>` bump allocation (`None` when it would exceed capacity; `alloc(0)` returns `Some((used, 0))`), `write(handle, index, value) -> bool`, `read(handle, index) -> Option<u64>`, `used()`, `capacity()`, `remaining()`, `reset()`.
7. **`build_index_naive(n, counters) -> Vec<Vec<u64>>`** — row `i` is `[0, 1, ..., i-1]`; one counted allocation per row. **`build_index_arena(n, arena, counters) -> Vec<(usize, usize)>`** — same rows as arena handles; exactly one counted allocation.

Every kernel must increment the counters *as it performs the operations* (a simulated 64-line direct-mapped cache, line = byte offset / 64, is the suggested model — the budgets in the tests are calibrated to it). Do not fake-out with hardcoded counter values: tests use sizes you cannot see.

Constraints: std only, safe Rust, no wall-clock/`Instant` logic anywhere.

Run the tests:

```bash
./learn test 03-04
```

---

## 4. Further Reading

- Hennessy & Patterson, *Computer Architecture*, Ch. 5 — cache mapping, blocking, and the memory wall.
- `https://en.algorithmica.org/hpc/` (Algorithmica, H&P-derived HPC notes) — cache-oblivious and SIMD-friendly kernel writing.
- Rust std `HashMap` docs — hash-join probe semantics.
- Adrian Colyer's blog summaries of "What every programmer should know about memory" (Drepper, 2007) — locality intuition in depth.
