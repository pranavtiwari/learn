//! Data-Oriented Design (AoS vs. SoA), deterministic cache-line accounting,
//! and portable auto-vectorizable SIMD-friendly kernels.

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
    pub fn new() -> Self {
        Self::default()
    }

    pub fn with_capacity(cap: usize) -> Self {
        Self {
            id: Vec::with_capacity(cap),
            x: Vec::with_capacity(cap),
            y: Vec::with_capacity(cap),
            z: Vec::with_capacity(cap),
            vx: Vec::with_capacity(cap),
            vy: Vec::with_capacity(cap),
            vz: Vec::with_capacity(cap),
            mass: Vec::with_capacity(cap),
            tag: Vec::with_capacity(cap),
            active: Vec::with_capacity(cap),
            payload: Vec::with_capacity(cap),
        }
    }

    pub fn len(&self) -> usize {
        self.id.len()
    }

    pub fn is_empty(&self) -> bool {
        self.id.is_empty()
    }

    pub fn is_consistent(&self) -> bool {
        let n = self.id.len();
        self.x.len() == n
            && self.y.len() == n
            && self.z.len() == n
            && self.vx.len() == n
            && self.vy.len() == n
            && self.vz.len() == n
            && self.mass.len() == n
            && self.tag.len() == n
            && self.active.len() == n
            && self.payload.len() == n
    }

    pub fn push(&mut self, p: ParticleAoS) {
        self.id.push(p.id);
        self.x.push(p.x);
        self.y.push(p.y);
        self.z.push(p.z);
        self.vx.push(p.vx);
        self.vy.push(p.vy);
        self.vz.push(p.vz);
        self.mass.push(p.mass);
        self.tag.push(p.tag);
        self.active.push(p.active);
        self.payload.push(p.payload);
    }

    pub fn from_aos(aos: &[ParticleAoS]) -> Self {
        let mut soa = Self::with_capacity(aos.len());
        for &p in aos {
            soa.push(p);
        }
        soa
    }

    pub fn to_aos(&self) -> Vec<ParticleAoS> {
        assert!(self.is_consistent(), "ParticlesSoA column lengths must match");
        let mut out = Vec::with_capacity(self.len());
        for i in 0..self.len() {
            out.push(ParticleAoS {
                id: self.id[i],
                x: self.x[i],
                y: self.y[i],
                z: self.z[i],
                vx: self.vx[i],
                vy: self.vy[i],
                vz: self.vz[i],
                mass: self.mass[i],
                tag: self.tag[i],
                active: self.active[i],
                payload: self.payload[i],
            });
        }
        out
    }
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
    base_addr: usize,
    count: usize,
    stride_bytes: usize,
    access_width_bytes: usize,
    line_bytes: usize,
) -> usize {
    if count == 0 || access_width_bytes == 0 || line_bytes == 0 {
        return 0;
    }
    if stride_bytes == 0 {
        let l0 = base_addr / line_bytes;
        let l1 = base_addr.saturating_add(access_width_bytes - 1) / line_bytes;
        return l1 - l0 + 1;
    }

    let mut total = 0usize;
    let mut next_uncounted_line = 0usize;
    for i in 0..count {
        let start = base_addr.saturating_add(i.saturating_mul(stride_bytes));
        let end = start.saturating_add(access_width_bytes - 1);
        let l0 = start / line_bytes;
        let l1 = end / line_bytes;
        if next_uncounted_line <= l1 {
            let from = l0.max(next_uncounted_line);
            total += (l1 - from) + 1;
            next_uncounted_line = l1.saturating_add(1);
        }
    }
    total
}

fn build_report(
    base_addr: usize,
    elements: usize,
    stride_bytes: usize,
    useful_bytes_per_element: usize,
) -> CacheAccessReport {
    let lines = simulate_cache_lines(
        base_addr,
        elements,
        stride_bytes,
        useful_bytes_per_element,
        CACHE_LINE_BYTES,
    );
    let bytes_transferred = lines.saturating_mul(CACHE_LINE_BYTES);
    let useful_bytes = elements.saturating_mul(useful_bytes_per_element);
    let utilization = if bytes_transferred == 0 {
        1.0
    } else {
        (useful_bytes as f64 / bytes_transferred as f64).min(1.0)
    };
    CacheAccessReport {
        elements,
        stride_bytes,
        useful_bytes_per_element,
        cache_lines_touched: lines,
        bytes_transferred,
        useful_bytes,
        utilization,
    }
}

pub fn analyze_aos_scan(
    aos: &[ParticleAoS],
    useful_bytes_per_element: usize,
) -> CacheAccessReport {
    let base_addr = if aos.is_empty() {
        0
    } else {
        aos.as_ptr() as usize
    };
    build_report(
        base_addr,
        aos.len(),
        std::mem::size_of::<ParticleAoS>(),
        useful_bytes_per_element,
    )
}

pub fn analyze_soa_scan(slice: &[f32]) -> CacheAccessReport {
    let base_addr = if slice.is_empty() {
        0
    } else {
        slice.as_ptr() as usize
    };
    build_report(
        base_addr,
        slice.len(),
        std::mem::size_of::<f32>(),
        std::mem::size_of::<f32>(),
    )
}

pub fn split_simd_aligned(slice: &[f32]) -> (&[f32], &[f32], &[f32]) {
    let align_bytes = SIMD_LANES_F32 * std::mem::size_of::<f32>();
    let offset = slice.as_ptr().align_offset(align_bytes);
    if offset >= slice.len() || slice.len() - offset < SIMD_LANES_F32 {
        return (slice, &[], &[]);
    }
    let (head, rest) = slice.split_at(offset);
    let body_len = rest.len() - (rest.len() % SIMD_LANES_F32);
    let (mid, tail) = rest.split_at(body_len);
    (head, mid, tail)
}

pub fn dot_scalar(a: &[f32], b: &[f32]) -> Option<f32> {
    if a.len() != b.len() {
        return None;
    }
    let mut sum = 0.0f32;
    for (&x, &y) in a.iter().zip(b.iter()) {
        sum += x * y;
    }
    Some(sum)
}

pub fn dot_simd_chunked(a: &[f32], b: &[f32]) -> Option<f32> {
    if a.len() != b.len() {
        return None;
    }
    // 8 independent accumulators break loop-carried FP dependency chains so
    // LLVM can emit packed SIMD FMA/mul-add instructions across chunks.
    let mut lanes = [0.0f32; SIMD_LANES_F32];
    let chunks_a = a.chunks_exact(SIMD_LANES_F32);
    let chunks_b = b.chunks_exact(SIMD_LANES_F32);
    let rem_a = chunks_a.remainder();
    let rem_b = chunks_b.remainder();

    for (ca, cb) in chunks_a.zip(chunks_b) {
        for k in 0..SIMD_LANES_F32 {
            lanes[k] += ca[k] * cb[k];
        }
    }

    // Balanced pairwise reduction tree across the 8 lane accumulators.
    let s01 = lanes[0] + lanes[1];
    let s23 = lanes[2] + lanes[3];
    let s45 = lanes[4] + lanes[5];
    let s67 = lanes[6] + lanes[7];
    let mut total = (s01 + s23) + (s45 + s67);

    for (&x, &y) in rem_a.iter().zip(rem_b.iter()) {
        total += x * y;
    }
    Some(total)
}

pub fn scan_count_gt_scalar(values: &[f32], threshold: f32) -> usize {
    let mut count = 0usize;
    for &v in values {
        if v > threshold {
            count += 1;
        }
    }
    count
}

pub fn scan_count_gt_simd(values: &[f32], threshold: f32) -> usize {
    let (head, mid, tail) = split_simd_aligned(values);
    let mut count = scan_count_gt_scalar(head, threshold);

    let mut lane_counts = [0usize; SIMD_LANES_F32];
    for chunk in mid.chunks_exact(SIMD_LANES_F32) {
        for k in 0..SIMD_LANES_F32 {
            lane_counts[k] += usize::from(chunk[k] > threshold);
        }
    }
    count += (lane_counts[0] + lane_counts[1])
        + (lane_counts[2] + lane_counts[3])
        + (lane_counts[4] + lane_counts[5])
        + (lane_counts[6] + lane_counts[7]);

    count + scan_count_gt_scalar(tail, threshold)
}

pub fn filter_indices_above(values: &[f32], threshold: f32) -> Vec<usize> {
    let mut indices = Vec::new();
    for (idx, &v) in values.iter().enumerate() {
        if v > threshold {
            indices.push(idx);
        }
    }
    indices
}

pub fn filter_active_tagged_aos(aos: &[ParticleAoS], target_tag: u32) -> Vec<u64> {
    let mut ids = Vec::new();
    for p in aos {
        if p.active && p.tag == target_tag {
            ids.push(p.id);
        }
    }
    ids
}

pub fn filter_active_tagged_soa(soa: &ParticlesSoA, target_tag: u32) -> Vec<u64> {
    assert!(soa.is_consistent(), "ParticlesSoA column lengths must match");
    let mut ids = Vec::new();
    for ((&active, &tag), &id) in soa
        .active
        .iter()
        .zip(soa.tag.iter())
        .zip(soa.id.iter())
    {
        if active && tag == target_tag {
            ids.push(id);
        }
    }
    ids
}

pub fn step_aos(aos: &mut [ParticleAoS], dt: f32) {
    for p in aos {
        if p.active {
            p.x += p.vx * dt;
            p.y += p.vy * dt;
            p.z += p.vz * dt;
        }
    }
}

fn step_axis_chunked(pos: &mut [f32], vel: &[f32], active: &[bool], dt: f32) {
    let mut p_chunks = pos.chunks_exact_mut(SIMD_LANES_F32);
    let mut v_chunks = vel.chunks_exact(SIMD_LANES_F32);
    let mut a_chunks = active.chunks_exact(SIMD_LANES_F32);

    for ((pc, vc), ac) in (&mut p_chunks).zip(&mut v_chunks).zip(&mut a_chunks) {
        for k in 0..SIMD_LANES_F32 {
            let next = pc[k] + vc[k] * dt;
            pc[k] = if ac[k] { next } else { pc[k] };
        }
    }

    for ((p, &v), &act) in p_chunks
        .into_remainder()
        .iter_mut()
        .zip(v_chunks.remainder())
        .zip(a_chunks.remainder())
    {
        if act {
            *p += v * dt;
        }
    }
}

pub fn step_soa(soa: &mut ParticlesSoA, dt: f32) {
    assert!(soa.is_consistent(), "ParticlesSoA column lengths must match");
    step_axis_chunked(&mut soa.x, &soa.vx, &soa.active, dt);
    step_axis_chunked(&mut soa.y, &soa.vy, &soa.active, dt);
    step_axis_chunked(&mut soa.z, &soa.vz, &soa.active, dt);
}
