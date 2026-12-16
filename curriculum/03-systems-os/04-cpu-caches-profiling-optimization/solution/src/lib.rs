//! Cache/branch/allocation optimization lab with deterministic counters.
//! No wall-clock assertions: counters model a 64-line direct-mapped cache
//! (64 lines x 64 B = 4 KiB simulated L1), 8 B per f64 element.
use std::collections::HashMap;

#[derive(Debug, Default, Clone, Copy, PartialEq, Eq)]
pub struct Counters {
    pub loads: u64,
    pub stores: u64,
    pub cache_hits: u64,
    pub cache_misses: u64,
    pub branches: u64,
    pub branch_mispredicts: u64,
    pub comparisons: u64,
    pub allocations: u64,
    pub allocated_bytes: u64,
}
impl Counters {
    pub fn new() -> Self { Self::default() }
    pub fn accesses(&self) -> u64 { self.loads + self.stores }
    pub fn cache_hit_rate(&self) -> f64 {
        let total = self.cache_hits + self.cache_misses;
        if total == 0 { 0.0 } else { self.cache_hits as f64 / total as f64 }
    }
}

/// Direct-mapped simulated cache: line index -> slot `line % 64`.
struct SimCache { slots: Vec<Option<u64>> }
impl SimCache {
    fn new() -> Self { Self { slots: vec![None; 64] } }
    fn touch(&mut self, line: u64, c: &mut Counters) {
        let s = (line % 64) as usize;
        if self.slots[s] == Some(line) { c.cache_hits += 1; } else { c.cache_misses += 1; self.slots[s] = Some(line); }
    }
}
fn line64(byte_offset: u64) -> u64 { byte_offset / 64 }
const F64: u64 = 8;

// ---------- Matrix multiply ----------
pub fn matmul_naive(a: &[f64], b: &[f64], n: usize, counters: &mut Counters) -> Vec<f64> {
    assert_eq!(a.len(), n * n, "a must have n*n elements");
    assert_eq!(b.len(), n * n, "b must have n*n elements");
    counters.allocations += 1;
    counters.allocated_bytes += (n * n) as u64 * F64;
    let boff = (n * n) as u64 * F64;
    let coff = 2 * (n * n) as u64 * F64;
    let mut cache = SimCache::new();
    let mut out = vec![0.0f64; n * n];
    for i in 0..n {
        for j in 0..n {
            let mut acc = 0.0f64;
            for k in 0..n {
                let ai = i * n + k;
                counters.loads += 1; cache.touch(line64(ai as u64 * F64), counters);
                counters.loads += 1; cache.touch(line64(boff + (k * n + j) as u64 * F64), counters);
                acc += a[ai] * b[k * n + j];
            }
            out[i * n + j] = acc;
            counters.stores += 1; cache.touch(line64(coff + (i * n + j) as u64 * F64), counters);
        }
    }
    out
}

pub fn matmul_blocked(a: &[f64], b: &[f64], n: usize, block: usize, counters: &mut Counters) -> Vec<f64> {
    assert_eq!(a.len(), n * n, "a must have n*n elements");
    assert_eq!(b.len(), n * n, "b must have n*n elements");
    let block = block.max(1);
    counters.allocations += 1;
    counters.allocated_bytes += (n * n) as u64 * F64;
    let boff = (n * n) as u64 * F64;
    let coff = 2 * (n * n) as u64 * F64;
    let mut cache = SimCache::new();
    let mut out = vec![0.0f64; n * n];
    for idx in 0..n * n { counters.stores += 1; cache.touch(line64(coff + idx as u64 * F64), counters); }
    let mut ii = 0;
    while ii < n {
        let i_end = (ii + block).min(n);
        let mut jj = 0;
        while jj < n {
            let j_end = (jj + block).min(n);
            let mut kk = 0;
            while kk < n {
                let k_end = (kk + block).min(n);
                for i in ii..i_end {
                    for k in kk..k_end {
                        let ai = i * n + k;
                        counters.loads += 1; cache.touch(line64(ai as u64 * F64), counters);
                        let av = a[ai];
                        for j in jj..j_end {
                            let bi = k * n + j;
                            counters.loads += 1; cache.touch(line64(boff + bi as u64 * F64), counters);
                            let ci = i * n + j;
                            counters.loads += 1; cache.touch(line64(coff + ci as u64 * F64), counters);
                            out[ci] += av * b[bi];
                            counters.stores += 1; cache.touch(line64(coff + ci as u64 * F64), counters);
                        }
                    }
                }
                kk = k_end;
            }
            jj = j_end;
        }
        ii = i_end;
    }
    out
}

// ---------- Column sums ----------
pub fn column_sums_naive(a: &[f64], rows: usize, cols: usize, counters: &mut Counters) -> Vec<f64> {
    assert_eq!(a.len(), rows * cols, "a must have rows*cols elements");
    counters.allocations += 1;
    counters.allocated_bytes += cols as u64 * F64;
    let mut cache = SimCache::new();
    let mut out = vec![0.0f64; cols];
    for j in 0..cols {
        for i in 0..rows {
            let idx = i * cols + j;
            counters.loads += 1; cache.touch(line64(idx as u64 * F64), counters);
            out[j] += a[idx];
        }
        counters.stores += 1;
    }
    out
}

pub fn column_sums_blocked(a: &[f64], rows: usize, cols: usize, block: usize, counters: &mut Counters) -> Vec<f64> {
    assert_eq!(a.len(), rows * cols, "a must have rows*cols elements");
    let block = block.max(1);
    counters.allocations += 1;
    counters.allocated_bytes += cols as u64 * F64;
    let mut cache = SimCache::new();
    let mut out = vec![0.0f64; cols];
    let mut ii = 0;
    while ii < rows {
        let i_end = (ii + block).min(rows);
        let mut jj = 0;
        while jj < cols {
            let j_end = (jj + block).min(cols);
            for i in ii..i_end {
                for j in jj..j_end {
                    let idx = i * cols + j;
                    counters.loads += 1; cache.touch(line64(idx as u64 * F64), counters);
                    out[j] += a[idx];
                }
            }
            jj = j_end;
        }
        ii = i_end;
    }
    for _ in 0..cols { counters.stores += 1; }
    out
}

// ---------- Branchy vs branchless clamp-sum ----------
pub fn sum_clamped_naive(data: &[i64], lo: i64, hi: i64, counters: &mut Counters) -> i64 {
    let mut acc: i64 = 0;
    let mut prev_taken = false;
    for &v in data {
        counters.loads += 1;
        counters.branches += 1;
        counters.comparisons += 1;
        let taken = v < lo;
        let val = if taken { lo } else {
            counters.comparisons += 1;
            if v > hi { hi } else { v }
        };
        let clamp_taken = val != v;
        if clamp_taken != prev_taken { counters.branch_mispredicts += 1; }
        prev_taken = clamp_taken;
        acc += val;
    }
    acc
}

pub fn sum_clamped_branchless(data: &[i64], lo: i64, hi: i64, counters: &mut Counters) -> i64 {
    let mut acc: i64 = 0;
    for &v in data {
        counters.loads += 1;
        counters.comparisons += 1;
        acc += v.clamp(lo, hi);
    }
    acc
}

// ---------- Hash join ----------
pub fn hash_join_naive(left: &[(u64, u64)], right: &[(u64, u64)], counters: &mut Counters) -> Vec<(u64, u64, u64)> {
    counters.allocations += 1;
    let mut out = Vec::new();
    for &(lk, lv) in left {
        for &(rk, rv) in right {
            counters.comparisons += 1;
            if lk == rk { out.push((lk, lv, rv)); }
        }
    }
    counters.allocated_bytes += (out.len() as u64) * 24;
    out
}

pub fn hash_join_indexed(left: &[(u64, u64)], right: &[(u64, u64)], counters: &mut Counters) -> Vec<(u64, u64, u64)> {
    counters.allocations += 1;
    counters.allocated_bytes += (right.len() as u64) * (8 + 24);
    let mut index: HashMap<u64, Vec<u64>> = HashMap::new();
    for &(rk, rv) in right { index.entry(rk).or_default().push(rv); }
    let mut out = Vec::new();
    for &(lk, lv) in left {
        counters.comparisons += 1;
        if let Some(values) = index.get(&lk) {
            for &rv in values { out.push((lk, lv, rv)); }
        }
    }
    counters.allocated_bytes += (out.len() as u64) * 24;
    out
}

// ---------- Arena ----------
#[derive(Debug, Clone)]
pub struct Arena { buf: Vec<u64>, used: usize }
impl Arena {
    pub fn new(capacity: usize) -> Self { Self { buf: vec![0; capacity], used: 0 } }
    pub fn alloc(&mut self, n: usize) -> Option<(usize, usize)> {
        if self.used + n > self.buf.len() { return None; }
        let start = self.used;
        self.used += n;
        Some((start, n))
    }
    pub fn write(&mut self, handle: (usize, usize), index: usize, value: u64) -> bool {
        let (start, len) = handle;
        if index >= len || start + index >= self.buf.len() { return false; }
        self.buf[start + index] = value;
        true
    }
    pub fn read(&self, handle: (usize, usize), index: usize) -> Option<u64> {
        let (start, len) = handle;
        if index >= len { return None; }
        self.buf.get(start + index).copied()
    }
    pub fn used(&self) -> usize { self.used }
    pub fn capacity(&self) -> usize { self.buf.len() }
    pub fn remaining(&self) -> usize { self.buf.len() - self.used }
    pub fn reset(&mut self) { self.used = 0; }
}

pub fn build_index_naive(n: usize, counters: &mut Counters) -> Vec<Vec<u64>> {
    let mut out = Vec::with_capacity(n);
    for i in 0..n {
        counters.allocations += 1;
        counters.allocated_bytes += (i as u64) * 8;
        let mut row = Vec::with_capacity(i);
        for v in 0..i { row.push(v as u64); counters.stores += 1; }
        out.push(row);
    }
    out
}

pub fn build_index_arena(n: usize, arena: &mut Arena, counters: &mut Counters) -> Vec<(usize, usize)> {
    counters.allocations += 1;
    let total: usize = (0..n).sum();
    counters.allocated_bytes += (arena.capacity() as u64) * 8;
    let mut out = Vec::with_capacity(n);
    for i in 0..n {
        // If the arena is too small, later rows come back as empty handles
        // at the current cursor; callers check arena capacity up front.
        let handle = arena.alloc(i).unwrap_or((arena.used(), 0));
        for v in 0..i {
            arena.write(handle, v, v as u64);
            counters.stores += 1;
        }
        out.push(handle);
    }
    let _ = total;
    out
}
