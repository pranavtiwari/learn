//! TODO: implement the AoS/SoA data layouts, cache-line accounting, and
//! portable auto-vectorizable SIMD kernels. See README for the exact API.

pub const CACHE_LINE_BYTES: usize = 64;
pub const SIMD_LANES_F32: usize = 8;

#[repr(C)]
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct ParticleAoS {
    pub id: u64,
    pub x: f32,
    pub y: f32,
    pub z: f32,
    pub vx: f32,
    pub vy: f32,
    pub vz: f32,
    pub mass: f32,
    pub tag: u32,
    pub active: bool,
    pub payload: [u8; 23],
}

#[derive(Debug, Clone, PartialEq, Default)]
pub struct ParticlesSoA {
    pub id: Vec<u64>,
    pub x: Vec<f32>,
    pub y: Vec<f32>,
    pub z: Vec<f32>,
    pub vx: Vec<f32>,
    pub vy: Vec<f32>,
    pub vz: Vec<f32>,
    pub mass: Vec<f32>,
    pub tag: Vec<u32>,
    pub active: Vec<bool>,
    pub payload: Vec<[u8; 23]>,
}

impl ParticlesSoA {
    pub fn new() -> Self { todo!("implement ParticlesSoA::new") }
    pub fn with_capacity(_cap: usize) -> Self { todo!("implement ParticlesSoA::with_capacity") }
    pub fn len(&self) -> usize { todo!("implement ParticlesSoA::len") }
    pub fn is_empty(&self) -> bool { todo!("implement ParticlesSoA::is_empty") }
    pub fn is_consistent(&self) -> bool { todo!("implement ParticlesSoA::is_consistent") }
    pub fn push(&mut self, _p: ParticleAoS) { todo!("implement ParticlesSoA::push") }
    pub fn from_aos(_aos: &[ParticleAoS]) -> Self { todo!("implement ParticlesSoA::from_aos") }
    pub fn to_aos(&self) -> Vec<ParticleAoS> { todo!("implement ParticlesSoA::to_aos") }
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct CacheAccessReport {
    pub elements: usize,
    pub stride_bytes: usize,
    pub useful_bytes_per_element: usize,
    pub cache_lines_touched: usize,
    pub bytes_transferred: usize,
    pub useful_bytes: usize,
    pub utilization: f64,
}

pub fn simulate_cache_lines(
    _base_addr: usize,
    _count: usize,
    _stride_bytes: usize,
    _access_width_bytes: usize,
    _line_bytes: usize,
) -> usize {
    todo!("implement simulate_cache_lines")
}

pub fn analyze_aos_scan(
    _aos: &[ParticleAoS],
    _useful_bytes_per_element: usize,
) -> CacheAccessReport {
    todo!("implement analyze_aos_scan")
}

pub fn analyze_soa_scan(_slice: &[f32]) -> CacheAccessReport {
    todo!("implement analyze_soa_scan")
}

pub fn split_simd_aligned(_slice: &[f32]) -> (&[f32], &[f32], &[f32]) {
    todo!("implement split_simd_aligned")
}

pub fn dot_scalar(_a: &[f32], _b: &[f32]) -> Option<f32> {
    todo!("implement dot_scalar")
}

pub fn dot_simd_chunked(_a: &[f32], _b: &[f32]) -> Option<f32> {
    todo!("implement dot_simd_chunked")
}

pub fn scan_count_gt_scalar(_values: &[f32], _threshold: f32) -> usize {
    todo!("implement scan_count_gt_scalar")
}

pub fn scan_count_gt_simd(_values: &[f32], _threshold: f32) -> usize {
    todo!("implement scan_count_gt_simd")
}

pub fn filter_indices_above(_values: &[f32], _threshold: f32) -> Vec<usize> {
    todo!("implement filter_indices_above")
}

pub fn filter_active_tagged_aos(_aos: &[ParticleAoS], _target_tag: u32) -> Vec<u64> {
    todo!("implement filter_active_tagged_aos")
}

pub fn filter_active_tagged_soa(_soa: &ParticlesSoA, _target_tag: u32) -> Vec<u64> {
    todo!("implement filter_active_tagged_soa")
}

pub fn step_aos(_aos: &mut [ParticleAoS], _dt: f32) {
    todo!("implement step_aos")
}

pub fn step_soa(_soa: &mut ParticlesSoA, _dt: f32) {
    todo!("implement step_soa")
}
