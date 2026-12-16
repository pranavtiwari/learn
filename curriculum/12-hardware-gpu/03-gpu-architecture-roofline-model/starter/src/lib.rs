//! TODO: implement the GPU roofline / warp simulator. See README.

use std::collections::HashSet;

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
    pub fn example_gpu() -> Self { todo!("implement GpuSpec::example_gpu") }
    pub fn ridge_point(&self) -> f64 { todo!("implement GpuSpec::ridge_point") }
    pub fn max_warps_per_sm(&self) -> u32 { todo!("implement GpuSpec::max_warps_per_sm") }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Bound { ComputeBound, MemoryBound }
impl Bound { pub fn as_str(&self) -> &'static str { todo!("implement Bound::as_str") } }

pub fn operational_intensity(_flops: u64, _bytes: u64) -> f64 { todo!("implement operational_intensity") }
pub fn ridge_point(_spec: &GpuSpec) -> f64 { todo!("implement ridge_point") }
pub fn roofline_bound(_spec: &GpuSpec, _flops: u64, _bytes: u64) -> Bound { todo!("implement roofline_bound") }
pub fn attainable_flops(_spec: &GpuSpec, _intensity: f64) -> f64 { todo!("implement attainable_flops") }
pub fn predicted_time_ns(_spec: &GpuSpec, _flops: u64, _bytes: u64) -> f64 { todo!("implement predicted_time_ns") }

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct KernelStats { pub flops: u64, pub bytes_accessed: u64 }
impl KernelStats {
    pub fn new(_flops: u64, _bytes_accessed: u64) -> Self { todo!("implement KernelStats::new") }
    pub fn intensity(&self) -> f64 { todo!("implement KernelStats::intensity") }
    pub fn bound(&self, _spec: &GpuSpec) -> Bound { todo!("implement KernelStats::bound") }
    pub fn predicted_time_ns(&self, _spec: &GpuSpec) -> f64 { todo!("implement KernelStats::predicted_time_ns") }
}

#[derive(Debug, Clone, Copy, PartialEq, Default)]
pub struct WarpReport {
    pub warps_considered: usize,
    pub executed_warp_instructions: u64,
    pub active_lanes: u64,
    pub wasted_lanes: u64,
    pub lane_efficiency: f64,
}
pub fn analyze_warps(_active_lanes_per_path: &[u32], _warp_size: u32) -> WarpReport { todo!("implement analyze_warps") }

#[derive(Debug, Clone, Copy, PartialEq, Default)]
pub struct CoalescingReport {
    pub transactions: usize,
    pub unique_transactions: usize,
    pub requested_bytes: u64,
    pub transferred_bytes: u64,
    pub efficiency: f64,
}
pub fn analyze_coalescing(_byte_addresses: &[u64], _element_bytes: u64, _transaction_bytes: u64) -> CoalescingReport { todo!("implement analyze_coalescing") }

#[derive(Debug, Clone, Copy, PartialEq, Default)]
pub struct BankReport {
    pub accesses: usize,
    pub max_degree: u32,
    pub access_cycles: u32,
    pub extra_cycles: u32,
}
pub fn analyze_bank_conflicts(_byte_addresses: &[u64], _banks: u32, _bank_width_bytes: usize) -> BankReport { todo!("implement analyze_bank_conflicts") }

pub fn theoretical_occupancy(_spec: &GpuSpec, _threads_per_block: u32, _shared_bytes_per_block: usize) -> f64 { todo!("implement theoretical_occupancy") }

pub fn matmul_naive(_a: &[f64], _b: &[f64], _n: usize) -> Option<Vec<f64>> { todo!("implement matmul_naive") }
pub fn matmul_tiled(_a: &[f64], _b: &[f64], _n: usize, _tile: usize) -> Option<Vec<f64>> { todo!("implement matmul_tiled") }
pub fn matmul_stats(_n: usize, _tile: Option<usize>) -> KernelStats { todo!("implement matmul_stats") }

// Keep the import used in the starter as in the solution skeleton.
#[allow(dead_code)]
fn _unused(_s: &HashSet<u64>) {}
