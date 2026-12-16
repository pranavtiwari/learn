# Lesson 12-03: GPU Architecture, Roofline Model & Memory-Bound vs. Compute-Bound Kernels

**Track:** `12-hardware-gpu` | **Difficulty:** L4 (Staff / Principal) | **Language:** Rust | **Est. Time:** 105 min  
**Prerequisite:** 03-04, 12-01

> Reference: Williams, Waterman & Patterson, *Roofline: An Insightful Visual Performance Model* (CACM 2009); [Memory Hierarchy](../../../papers/what-every-programmer-should-know-about-memory.md) and [FlashAttention](../../../papers/flashattention.md). Self-contained (no CUDA, no `12-01` imports): an analytical simulator plus a CPU tiled matmul.

---

## 1. Why This Matters

Modern GPUs deliver tens of teraFLOP/s of arithmetic throughput, yet real kernels frequently run at a tiny fraction of peak FLOP/s. Throwing more CUDA cores or Tensor Cores at a kernel cannot speed it up if it is starving for DRAM bytes. The **Roofline model** reduces that diagnosis to one ratio: **operational intensity** (`FLOP / byte`) compared against the hardware's **ridge point** (`peak_flops / peak_bandwidth`). Below the ridge, memory bandwidth bounds runtime; at or above the ridge, arithmetic throughput bounds runtime.

Even when a kernel's algorithmic intensity looks high on paper, three SIMT hardware taxes silently erode effective efficiency on every warp: **branch divergence** serializes mismatched control-flow paths across the 32-lane warp; **uncoalesced global loads** fetch whole 128-byte cache-line transactions for sparse lane addresses; and **shared-memory bank conflicts** serialize parallel on-chip reads into extra cycles. This lesson builds an analytical simulator for all four effects, then demonstrates how **shared-memory tiling** transforms an `O(n^3)`-load naive matrix multiplication from deeply memory-bound into compute-bound across the roofline ridge.

---

## 2. Core Mental Model

### 2.1 The Roofline Model

For a kernel executing `flops` floating-point operations while moving `bytes` across global memory:

- **Operational intensity:** `I = flops / bytes` (with `bytes == 0 && flops > 0` defined as `f64::INFINITY`, and `0 / 0` defined as `0.0`).
- **Ridge point:** `R = peak_flops_per_sec / peak_bandwidth_bytes_per_sec` (`20.0 FLOP/byte` for `GpuSpec::example_gpu()` at `30 TFLOP/s` and `1.5 TB/s`).
- **Bound & attainable throughput:** `I >= R` is `Bound::ComputeBound`; `I < R` is `Bound::MemoryBound`. Attainable FLOP/s is `min(peak_flops, I * peak_bandwidth)`, and predicted execution time is `max(flops / peak_flops, bytes / peak_bandwidth) * 1e9` nanoseconds.

```text
FLOP/s ^
       |  peak_flops ──────────────┐  ComputeBound (I >= ridge)
       |                  ╱ ridge  │
       |                ╱          │
       |   bw slope  ╱             │  MemoryBound (I < ridge)
       +───────────────────────────┴──> Operational Intensity (FLOP/byte)
       attainable = min(peak_flops, intensity * peak_bw)
```

### 2.2 Warps, Divergence, Coalescing, and Shared-Memory Banks

- **Warp divergence (`analyze_warps`):** A warp issues one instruction at a time under an active bitmask. Given `active_lanes_per_path`, each non-zero entry represents one serialized path executing 1 warp instruction (values above `warp_size` clamp to `warp_size`; zero entries execute no instruction). `lane_efficiency = active_lanes / (executed_warp_instructions * warp_size)`. Splitting a 32-lane warp evenly into `[16, 16]` executes 2 warp instructions for 32 active lanes out of 64 lane-slots (`0.5` efficiency).
- **Memory coalescing (`analyze_coalescing`):** Each lane accesses `element_bytes` at `byte_addresses[i]`. Hardware deduplicates addresses falling into the same `addr / transaction_bytes` segment (`transaction_bytes == 0` clamps to `1`). Thus `transferred_bytes = unique_transactions * txn_bytes` and `efficiency = min(1.0, requested_bytes / transferred_bytes)`. Thirty-two contiguous 4-byte lanes in 128-byte transactions transfer 1 segment (`1.0` efficiency); striding by 128 bytes forces 32 segments (`1/32` efficiency).
- **Shared-memory bank conflicts (`analyze_bank_conflicts`):** On-chip shared memory is partitioned into `banks` modules of `bank_width_bytes`. Address `a` maps to bank `(a / bank_width_bytes) % banks`. Simultaneous accesses to distinct banks complete in 1 cycle (`extra_cycles = 0`), whereas `k` lanes hitting the same bank serialize over `max_degree = k` cycles (`extra_cycles = k - 1`).

### 2.3 Theoretical Occupancy

`theoretical_occupancy(spec, threads_per_block, shared_bytes_per_block)` computes how full an SM stays:

```text
by_threads = max_threads_per_sm / threads_per_block
by_shared  = shared_memory_per_sm_bytes / shared_bytes_per_block   (unlimited if shared == 0)
blocks     = min(by_threads, by_shared)
occupancy  = min(max_warps_per_sm, blocks * ceil(threads_per_block / warp_size)) / max_warps_per_sm
```

### 2.4 Matrix Multiplication & Tiled Intensity

`matmul_naive` and `matmul_tiled` implement row-major `n x n` `f64` matrix multiplication (`2n^3` FLOPs). Analytically (`matmul_stats`):

- **Naive (`tile = None`):** Every inner FMA loads 1 element of `A` and 1 element of `B`, plus `n^2` output stores: `(2n^3 + n^2) * 8` bytes, giving intensity `≈ 0.125 FLOP/byte`—far below the teaching GPU's ridge of `20`.
- **Tiled (`tile = Some(t)`):** Each output tile `[i0..i_end) x [j0..j_end)` loads each clipped `h x d` tile of `A` and `d x w` tile of `B` once per `k`-tile, plus `n^2` stores. For large `n`, intensity approaches `t / 8` FLOP/byte—so `t = 256` reaches `~32 FLOP/byte`, crossing the ridge (`ComputeBound`).

### Failure Modes & Edge Cases

- **Zero & oversized inputs:** `bytes == 0 && flops > 0` returns `f64::INFINITY` intensity (`ComputeBound`); `(0, 0)` returns `0.0` intensity and `0.0` ns (`MemoryBound`). Empty slices or zero `warp_size`/`transaction_bytes`/`banks`/`bank_width_bytes` must never divide by zero or panic—return default/1.0-efficiency reports as specified.
- **Matmul shape & tile guards:** `n == 0` with empty `a`/`b` returns `Some(vec![])` (for `matmul_tiled`, only when `tile > 0`). Any length mismatch (`len != n * n`) or `tile == 0` returns `None`. `matmul_stats(n, Some(0))` and `matmul_stats(0, _)` return `bytes_accessed == 0`.
- **Clipped edge tiles:** Tiled traffic must clip boundary tiles via `(origin + tile).min(n)` so `tile == 1` matches `matmul_stats(n, None)` exactly and `tile >= n` loads `2n^2 + n^2` elements.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 12-03
```

Open `work/12-03/src/lib.rs` (crate `gpu_roofline`, safe Rust stdlib only) and implement the exact public API:

```rust
pub struct GpuSpec { /* name, peak_flops_per_sec, peak_bandwidth_bytes_per_sec, warp_size, num_sms, max_threads_per_sm, shared_memory_per_sm_bytes, shared_banks, bank_width_bytes */ }
impl GpuSpec {
    pub fn example_gpu() -> Self // 30e12 FLOP/s, 1.5e12 B/s, warp 32, 80 SMs, 2048 threads/SM, 164 KiB shared, 32 banks x 4B
    pub fn ridge_point(&self) -> f64
    pub fn max_warps_per_sm(&self) -> u32
}

pub enum Bound { ComputeBound, MemoryBound }
impl Bound { pub fn as_str(&self) -> &'static str } // "compute-bound" | "memory-bound"

pub fn operational_intensity(flops: u64, bytes: u64) -> f64
pub fn ridge_point(spec: &GpuSpec) -> f64
pub fn roofline_bound(spec: &GpuSpec, flops: u64, bytes: u64) -> Bound
pub fn attainable_flops(spec: &GpuSpec, intensity: f64) -> f64
pub fn predicted_time_ns(spec: &GpuSpec, flops: u64, bytes: u64) -> f64

pub struct KernelStats { pub flops: u64, pub bytes_accessed: u64 }
impl KernelStats {
    pub fn new(flops: u64, bytes_accessed: u64) -> Self
    pub fn intensity(&self) -> f64
    pub fn bound(&self, spec: &GpuSpec) -> Bound
    pub fn predicted_time_ns(&self, spec: &GpuSpec) -> f64
}

pub fn analyze_warps(active_lanes_per_path: &[u32], warp_size: u32) -> WarpReport
pub fn analyze_coalescing(byte_addresses: &[u64], element_bytes: u64, transaction_bytes: u64) -> CoalescingReport
pub fn analyze_bank_conflicts(byte_addresses: &[u64], banks: u32, bank_width_bytes: usize) -> BankReport
pub fn theoretical_occupancy(spec: &GpuSpec, threads_per_block: u32, shared_bytes_per_block: usize) -> f64
pub fn matmul_naive(a: &[f64], b: &[f64], n: usize) -> Option<Vec<f64>>
pub fn matmul_tiled(a: &[f64], b: &[f64], n: usize, tile: usize) -> Option<Vec<f64>>
pub fn matmul_stats(n: usize, tile: Option<usize>) -> KernelStats
```

Run the automated test suite:

```bash
./learn test 12-03
./learn test 12-03 --solution
```

---

## 4. Further Reading

- Samuel Williams, Andrew Waterman & David Patterson, *Roofline: An Insightful Visual Performance Model for Multicore Architectures* (CACM 2009).
- Dao et al., *FlashAttention: Fast and Memory-Efficient Exact Attention with IO-Awareness* — [papers/flashattention.md](../../../papers/flashattention.md).
- Ulrich Drepper, *What Every Programmer Should Know About Memory* — [papers/what-every-programmer-should-know-about-memory.md](../../../papers/what-every-programmer-should-know-about-memory.md).
- NVIDIA CUDA C++ Programming Guide, "Coalesced Global Memory Access" and "Shared Memory Banks"; Kirk & Hwu, *Programming Massively Parallel Processors*.
