//! Analytical GPU simulator: warps/SIMT divergence, coalescing, shared-memory
//! bank conflicts, roofline bounds, occupancy, and tiled CPU matmul.

use std::collections::HashSet;

// ------------------------------------------------------------------- spec

#[derive(Debug, Clone, PartialEq)]
pub struct GpuSpec {
    pub name: String,
    pub peak_flops_per_sec: f64,
    pub peak_bandwidth_bytes_per_sec: f64,
    pub warp_size: u32,
    pub num_sms: u32,
    pub max_threads_per_sm: u32,
    pub shared_memory_per_sm_bytes: usize,
    pub shared_banks: u32,
    pub bank_width_bytes: usize,
}

impl GpuSpec {
    /// A fixed teaching GPU (not any vendor part): ridge point is exactly 20 FLOP/byte.
    pub fn example_gpu() -> Self {
        GpuSpec {
            name: "teaching-gpu".to_string(),
            peak_flops_per_sec: 30.0e12,
            peak_bandwidth_bytes_per_sec: 1.5e12,
            warp_size: 32,
            num_sms: 80,
            max_threads_per_sm: 2048,
            shared_memory_per_sm_bytes: 164 * 1024,
            shared_banks: 32,
            bank_width_bytes: 4,
        }
    }
    pub fn ridge_point(&self) -> f64 {
        if self.peak_bandwidth_bytes_per_sec <= 0.0 { f64::INFINITY } else { self.peak_flops_per_sec / self.peak_bandwidth_bytes_per_sec }
    }
    pub fn max_warps_per_sm(&self) -> u32 {
        if self.warp_size == 0 { 0 } else { self.max_threads_per_sm / self.warp_size }
    }
}

// ---------------------------------------------------------------- roofline

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Bound { ComputeBound, MemoryBound }

impl Bound {
    pub fn as_str(&self) -> &'static str {
        match self { Bound::ComputeBound => "compute-bound", Bound::MemoryBound => "memory-bound" }
    }
}

/// FLOP/byte. `bytes == 0 && flops > 0` is `INFINITY`; both zero is `0.0`.
pub fn operational_intensity(flops: u64, bytes: u64) -> f64 {
    if bytes == 0 { if flops == 0 { 0.0 } else { f64::INFINITY } } else { flops as f64 / bytes as f64 }
}

pub fn ridge_point(spec: &GpuSpec) -> f64 { spec.ridge_point() }

/// Intensity at/above the ridge is compute-bound; below it, memory-bound.
pub fn roofline_bound(spec: &GpuSpec, flops: u64, bytes: u64) -> Bound {
    if operational_intensity(flops, bytes) >= spec.ridge_point() { Bound::ComputeBound } else { Bound::MemoryBound }
}

pub fn attainable_flops(spec: &GpuSpec, intensity: f64) -> f64 {
    (intensity * spec.peak_bandwidth_bytes_per_sec).min(spec.peak_flops_per_sec)
}

/// `max(flops/peak_flops, bytes/peak_bw)` in nanoseconds; zero work is 0.
pub fn predicted_time_ns(spec: &GpuSpec, flops: u64, bytes: u64) -> f64 {
    let t_flops = if spec.peak_flops_per_sec > 0.0 { flops as f64 / spec.peak_flops_per_sec } else if flops > 0 { f64::INFINITY } else { 0.0 };
    let t_bytes = if spec.peak_bandwidth_bytes_per_sec > 0.0 { bytes as f64 / spec.peak_bandwidth_bytes_per_sec } else if bytes > 0 { f64::INFINITY } else { 0.0 };
    t_flops.max(t_bytes) * 1e9
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct KernelStats { pub flops: u64, pub bytes_accessed: u64 }

impl KernelStats {
    pub fn new(flops: u64, bytes_accessed: u64) -> Self { KernelStats { flops, bytes_accessed } }
    pub fn intensity(&self) -> f64 { operational_intensity(self.flops, self.bytes_accessed) }
    pub fn bound(&self, spec: &GpuSpec) -> Bound { roofline_bound(spec, self.flops, self.bytes_accessed) }
    pub fn predicted_time_ns(&self, spec: &GpuSpec) -> f64 { predicted_time_ns(spec, self.flops, self.bytes_accessed) }
}

// ------------------------------------------------------------------- warps

#[derive(Debug, Clone, Copy, PartialEq, Default)]
pub struct WarpReport {
    pub warps_considered: usize,
    pub executed_warp_instructions: u64,
    pub active_lanes: u64,
    pub wasted_lanes: u64,
    pub lane_efficiency: f64,
}

/// Each non-zero entry is one divergent path of a warp (serialized: 1 warp
/// instruction at that mask). Entries above `warp_size` are clamped.
/// Empty input: efficiency 1.0, everything else 0. `warp_size == 0`: all zero
/// except efficiency 1.0 (no meaningful warp to waste lanes on).
pub fn analyze_warps(active_lanes_per_path: &[u32], warp_size: u32) -> WarpReport {
    if warp_size == 0 || active_lanes_per_path.is_empty() {
        return WarpReport { warps_considered: active_lanes_per_path.len(), lane_efficiency: 1.0, ..Default::default() };
    }
    let mut executed = 0u64; let mut active = 0u64;
    for &a in active_lanes_per_path {
        let a = a.min(warp_size) as u64;
        if a > 0 { executed += 1; active += a; }
    }
    let capacity = executed * warp_size as u64;
    WarpReport {
        warps_considered: active_lanes_per_path.len(),
        executed_warp_instructions: executed,
        active_lanes: active,
        wasted_lanes: capacity.saturating_sub(active),
        lane_efficiency: if capacity == 0 { 1.0 } else { active as f64 / capacity as f64 },
    }
}

// -------------------------------------------------------------- coalescing

#[derive(Debug, Clone, Copy, PartialEq, Default)]
pub struct CoalescingReport {
    pub transactions: usize,
    pub unique_transactions: usize,
    pub requested_bytes: u64,
    pub transferred_bytes: u64,
    pub efficiency: f64,
}

/// `byte_addresses[i]` is lane i's byte address. Distinct `addr/transaction`
/// segments are transferred once; efficiency = requested/transferred (capped
/// at 1.0). `transaction_bytes == 0` is treated as 1. Empty input: efficiency 1.0.
pub fn analyze_coalescing(byte_addresses: &[u64], element_bytes: u64, transaction_bytes: u64) -> CoalescingReport {
    let txn = transaction_bytes.max(1);
    let mut seen: HashSet<u64> = HashSet::new();
    for &a in byte_addresses { seen.insert(a / txn); }
    let requested = byte_addresses.len() as u64 * element_bytes;
    let transferred = seen.len() as u64 * txn;
    CoalescingReport {
        transactions: byte_addresses.len(),
        unique_transactions: seen.len(),
        requested_bytes: requested,
        transferred_bytes: transferred,
        efficiency: if transferred == 0 { 1.0 } else { (requested as f64 / transferred as f64).min(1.0) },
    }
}

// ------------------------------------------------------------ bank conflicts

#[derive(Debug, Clone, Copy, PartialEq, Default)]
pub struct BankReport {
    pub accesses: usize,
    pub max_degree: u32,
    /// Warp shared-memory cycles for this access set = max bank occupancy.
    pub access_cycles: u32,
    pub extra_cycles: u32,
}

/// Banks are `(addr / bank_width) % banks`. `banks == 0` or width 0: empty report.
pub fn analyze_bank_conflicts(byte_addresses: &[u64], banks: u32, bank_width_bytes: usize) -> BankReport {
    if banks == 0 || bank_width_bytes == 0 || byte_addresses.is_empty() { return BankReport::default(); }
    let mut counts = vec![0u32; banks as usize];
    for &a in byte_addresses {
        let bank = ((a / bank_width_bytes as u64) % banks as u64) as usize;
        counts[bank] += 1;
    }
    let max_degree = counts.iter().copied().max().unwrap_or(0);
    BankReport {
        accesses: byte_addresses.len(),
        max_degree,
        access_cycles: max_degree,
        extra_cycles: max_degree.saturating_sub(1),
    }
}

// --------------------------------------------------------------- occupancy

/// Blocks/SM = min(by threads, by shared memory); shared 0 means no limit.
/// Active warps = blocks * ceil(threads_per_block / warp_size), capped.
/// `threads_per_block == 0` gives 0.0.
pub fn theoretical_occupancy(spec: &GpuSpec, threads_per_block: u32, shared_bytes_per_block: usize) -> f64 {
    let max_warps = spec.max_warps_per_sm();
    if threads_per_block == 0 || max_warps == 0 { return 0.0; }
    let by_threads = spec.max_threads_per_sm / threads_per_block;
    let by_shared = if shared_bytes_per_block == 0 { u32::MAX } else { (spec.shared_memory_per_sm_bytes / shared_bytes_per_block) as u32 };
    let blocks = by_threads.min(by_shared);
    let warps_per_block = (threads_per_block + spec.warp_size - 1) / spec.warp_size;
    let active = (blocks * warps_per_block).min(max_warps);
    active as f64 / max_warps as f64
}

// ------------------------------------------------------------------ matmul

fn matmul_shape(a: &[f64], b: &[f64], n: usize) -> bool {
    a.len() == n.saturating_mul(n) && b.len() == n.saturating_mul(n)
}

/// Row-major `n x n` times `n x n`. `None` on length mismatch.
pub fn matmul_naive(a: &[f64], b: &[f64], n: usize) -> Option<Vec<f64>> {
    if !matmul_shape(a, b, n) { return None; }
    let mut c = vec![0.0f64; n * n];
    for i in 0..n { for k in 0..n { let aik = a[i * n + k]; for j in 0..n { c[i * n + j] += aik * b[k * n + j]; } } }
    Some(c)
}

/// Blocked matmul with `tile x tile` tiles (edges clipped). Identical math to
/// naive up to summation order. `None` on mismatch or `tile == 0`.
pub fn matmul_tiled(a: &[f64], b: &[f64], n: usize, tile: usize) -> Option<Vec<f64>> {
    if tile == 0 || !matmul_shape(a, b, n) { return None; }
    let mut c = vec![0.0f64; n * n];
    let mut i0 = 0;
    while i0 < n {
        let mut k0 = 0;
        while k0 < n {
            let mut j0 = 0;
            while j0 < n {
                let i_end = (i0 + tile).min(n); let k_end = (k0 + tile).min(n); let j_end = (j0 + tile).min(n);
                for i in i0..i_end { for k in k0..k_end { let aik = a[i * n + k]; for j in j0..j_end { c[i * n + j] += aik * b[k * n + j]; } } }
                j0 += tile;
            }
            k0 += tile;
        }
        i0 += tile;
    }
    Some(c)
}

/// Analytical global-memory traffic for an `n x n` f64 matmul.
/// Naive: every inner step loads one A and one B element, plus `n^2` stores.
/// Tiled: each tile block loads its A/B tiles once per k-tile (edges clipped),
/// plus `n^2` stores. Element size 8 bytes.
pub fn matmul_stats(n: usize, tile: Option<usize>) -> KernelStats {
    let nn = n as u128;
    let flops = (2u128 * nn * nn * nn) as u64;
    let elems: u128 = match tile {
        None => 2 * nn * nn * nn + nn * nn,
        Some(t) => {
            if t == 0 || n == 0 { return KernelStats { flops: 0, bytes_accessed: 0 }; }
            let mut loaded: u128 = 0;
            let mut i0 = 0;
            while i0 < n {
                let h = (i0 + t).min(n) - i0;
                let mut j0 = 0;
                while j0 < n {
                    let w = (j0 + t).min(n) - j0;
                    let mut k0 = 0;
                    while k0 < n {
                        let d = (k0 + t).min(n) - k0;
                        loaded += (h * d) as u128 + (d * w) as u128;
                        k0 += t;
                    }
                    j0 += t;
                }
                i0 += t;
            }
            loaded + nn * nn
        }
    };
    KernelStats { flops, bytes_accessed: (elems * 8) as u64 }
}
