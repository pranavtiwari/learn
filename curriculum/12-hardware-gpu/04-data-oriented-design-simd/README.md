# Lesson 12-04: Data-Oriented Design (AoS vs. SoA) & SIMD Vectorization

**Track:** `12-hardware-gpu` | **Difficulty:** L3 (Systems Engineer) | **Language:** Rust | **Est. Time:** 90 min

> Reference: `03-04` (CPU caches, spatial locality & coherence); Mike Acton, *Data-Oriented Design* (CppCon 2014).

---

## 1. Why This Matters

Modern CPUs spend most of their energy and cycles moving bytes between DRAM, L3/L2/L1 caches, and vector registers rather than executing arithmetic. When an engineer designs around object-oriented convenience—storing an array of rich structs (`Vec<ParticleAoS>`, or **Array-of-Structs**)—every hot loop pays a steep memory-bandwidth tax:

1. **Cache-line waste:** Hardware loads memory in 64-byte cache lines (`CACHE_LINE_BYTES`). If `ParticleAoS` is 64 bytes wide (mixing hot coordinates `x, y, z` with cold `id` and `payload` metadata) and a pass only inspects `x` (4 bytes), each element pulls an entire 64-byte cache line for 4 useful bytes—**6.25% cache-line utilization** and 16× wasted memory traffic.
2. **Scalar dependency chains vs. SIMD lanes:** Even after packing hot fields into **Struct-of-Arrays** (`ParticlesSoA`, where `x` is a contiguous `Vec<f32>` holding 16 floats per cache line), a naive loop like `sum += a[i] * b[i]` introduces a *loop-carried dependency* on `sum`. Because IEEE-754 floating-point addition is not strictly associative, the compiler cannot reorder `sum` into parallel 8-lane SIMD registers (`AVX2` 256-bit / `NEON` pairs) unless you accumulate into independent lane slots or use a tree reduction.
3. **Aliasing & branching:** Mixing mutable and immutable references in one struct array or putting `if` branches inside inner loops blocks auto-vectorization. Splitting disjoint `Vec` slices and replacing branches with masked selects lets LLVM emit packed vector loads, FMAs, and blends portably across x86_64 and ARM64 with zero `unsafe` intrinsics.

---

## 2. Core Mental Model

### 2.1 AoS vs. SoA Memory Layout

```text
Array-of-Structs (AoS) — ParticleAoS = 64 bytes/struct:
  Line 0: [ id0(8) | x0 y0 z0 vx0 vy0 vz0 m0(28) | tag0 act0 pad0(28) ]  -> 1 `x` per 64B line!
  Line 1: [ id1(8) | x1 y1 z1 vx1 vy1 vz1 m1(28) | tag1 act1 pad1(28) ]  -> 1 `x` per 64B line!

Struct-of-Arrays (SoA) — ParticlesSoA:
  x[]:      Line 0: [ x0 | x1 | x2 | x3 | x4 | x5 | x6 | x7 | ... | x15 ]  -> 16 `x`s per 64B line!
  vx[]:     Line 0: [ vx0 | vx1 | ... | vx15 ]                           -> 16 `vx`s per 64B line!
  active[]: Line 0: [ a0 | a1 | ... | a63 ]                              -> 64 flags per 64B line!
```

Scanning a single `f32` column in SoA touches ~16× fewer cache lines than scanning `Vec<ParticleAoS>` and skips cold fields (`id`, `payload`) completely.

### 2.2 Alignment, Tail Handling, and Reduction Trees

Portable auto-vectorization relies on three structural patterns:

```text
Input slice: [ head (prologue) | aligned mid (k * 8 lanes) | tail (remainder < 8) ]
             |<-- unaligned -->|<--- 32B aligned, chunks_exact(8) --->|<-- scalar -->|

8-lane independent accumulators (dot_simd_chunked):
  lanes = [0.0; 8]
  for each 8-element chunk: lanes[k] += a[k] * b[k]   (no cross-lane dependency!)
  Pairwise reduction tree:
    ( (lanes[0]+lanes[1]) + (lanes[2]+lanes[3]) ) + ( (lanes[4]+lanes[5]) + (lanes[6]+lanes[7]) )
  + scalar tail loop over chunks_exact(8).remainder()
```

### 2.3 Failure Modes & Edge Cases

- **Empty & zero-width inputs:** `simulate_cache_lines` returns `0` whenever `count == 0`, `access_width_bytes == 0`, or `line_bytes == 0`. `analyze_aos_scan` / `analyze_soa_scan` on empty slices report `0` cache lines touched and `utilization = 1.0`.
- **Zero stride & unaligned multi-line accesses:** When `stride_bytes == 0`, all elements touch the same `[base_addr, base_addr + access_width_bytes)` interval (which spans 2 lines if `base_addr % line_bytes + access_width_bytes > line_bytes`).
- **Mismatched slice lengths:** `dot_scalar` and `dot_simd_chunked` return `None` when `a.len() != b.len()`, and `Some(0.0)` for empty slices.
- **SoA column invariant:** Every column in `ParticlesSoA` must share the exact same length (`is_consistent()`); `to_aos`, `filter_active_tagged_soa`, and `step_soa` assert consistency rather than silently dropping trailing elements.
- **`NaN` & inactive elements:** `v > threshold` evaluates `false` for `NaN` in both scalar and SIMD scan paths. In `step_soa`, inactive particles must preserve their existing `x, y, z` values untouched (prefer masked selection `if active { next } else { cur }` over multiplying `vx * 0.0`, which turns `inf`/`NaN` into `NaN`).
- **Floating-point associativity:** Reordering additions across 8 lanes can differ from sequential left-to-right `dot_scalar` by a few ULPs on non-integer `f32` inputs; differential tests check exact equality on integer values and tight tolerance on randomized floats.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 12-04
```

Open `work/12-04/src/lib.rs` and implement the exact public API (safe `std`-only Rust, zero external dependencies):

1. **Layouts & Conversion (`ParticleAoS`, `ParticlesSoA`):**
   - `CACHE_LINE_BYTES = 64`, `SIMD_LANES_F32 = 8`.
   - `ParticlesSoA::{new, with_capacity, len, is_empty, is_consistent, push, from_aos, to_aos}`.
2. **Deterministic Cache-Line Accounting:**
   - `simulate_cache_lines(base_addr, count, stride_bytes, access_width_bytes, line_bytes) -> usize` — count distinct cache lines touched by `count` strided accesses.
   - `analyze_aos_scan(aos, useful_bytes_per_element) -> CacheAccessReport` and `analyze_soa_scan(slice) -> CacheAccessReport`.
3. **Alignment & Portable Vectorizable Kernels:**
   - `split_simd_aligned(slice) -> (&[f32], &[f32], &[f32])` — split into unaligned head, 32-byte-aligned multiple-of-8 middle, and remainder tail.
   - `dot_scalar` and `dot_simd_chunked` (8-lane accumulators + pairwise tree + tail).
   - `scan_count_gt_scalar`, `scan_count_gt_simd`, and `filter_indices_above`.
   - `filter_active_tagged_aos` vs. `filter_active_tagged_soa` (touching only `active`, `tag`, `id`).
   - `step_aos` vs. `step_soa` (integrating active particle positions `p += v * dt` with chunked branchless selection).

Run the automated test suite:

```bash
./learn test 12-04
```

---

## 4. Further Reading

- Mike Acton, *"Data-Oriented Design and C++"* (CppCon 2014) — the foundational talk on cache lines, AoS vs. SoA, and hot/cold splitting.
- Ulrich Drepper, *"What Every Programmer Should Know About Memory"* (2007) — cache associativity, hardware prefetching, and spatial locality.
- Rust `std::slice::chunks_exact` and `pointer::align_offset` documentation — safe idioms that lower directly to SIMD vector loops.
- Intel / ARM Optimization Reference Manuals — loop-carried dependency chains and horizontal reduction trees.
