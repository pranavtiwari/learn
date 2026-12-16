use gpu_roofline::*;

fn approx(a: f64, b: f64) { assert!((a - b).abs() <= 1e-9 * b.abs().max(1.0), "{a} != {b}"); }

#[test]
fn example_gpu_and_ridge() {
    let s = GpuSpec::example_gpu();
    assert_eq!(s.warp_size, 32); assert_eq!(s.shared_banks, 32);
    approx(ridge_point(&s), 20.0); approx(s.ridge_point(), 20.0);
    assert_eq!(s.max_warps_per_sm(), s.max_threads_per_sm / 32);
}

#[test]
fn roofline_bound_cases() {
    let s = GpuSpec::example_gpu();
    assert_eq!(roofline_bound(&s, 20, 1), Bound::ComputeBound); // at ridge
    assert_eq!(roofline_bound(&s, 19, 1), Bound::MemoryBound);
    assert_eq!(roofline_bound(&s, 1_000_000, 1_000), Bound::ComputeBound);
    assert_eq!(roofline_bound(&s, 1_000, 1_000_000), Bound::MemoryBound);
    assert_eq!(roofline_bound(&s, 100, 0), Bound::ComputeBound); // infinite intensity
    assert_eq!(roofline_bound(&s, 0, 100), Bound::MemoryBound);
    assert_eq!(roofline_bound(&s, 0, 0), Bound::MemoryBound);
}

#[test]
fn intensity_and_attainable_and_time() {
    let s = GpuSpec::example_gpu();
    assert!(operational_intensity(100, 0).is_infinite());
    assert_eq!(operational_intensity(0, 0), 0.0);
    approx(operational_intensity(50, 10), 5.0);
    approx(attainable_flops(&s, 5.0), 5.0 * s.peak_bandwidth_bytes_per_sec);
    approx(attainable_flops(&s, 1000.0), s.peak_flops_per_sec);
    approx(attainable_flops(&s, f64::INFINITY), s.peak_flops_per_sec);
    // memory side dominates: 1.5e12 bytes at 1.5e12 B/s = 1s = 1e9 ns
    approx(predicted_time_ns(&s, 0, 1_500_000_000_000), 1e9);
    approx(predicted_time_ns(&s, 30_000_000_000_000, 0), 1e9);
    assert_eq!(predicted_time_ns(&s, 0, 0), 0.0);
    let k = KernelStats::new(100, 10);
    assert_eq!(k.bound(&s), Bound::MemoryBound);
    assert_eq!(k.bound(&s).as_str(), "memory-bound");
}

#[test]
fn warp_divergence() {
    let r = analyze_warps(&[32], 32);
    assert_eq!(r.executed_warp_instructions, 1); approx(r.lane_efficiency, 1.0); assert_eq!(r.wasted_lanes, 0);
    let r = analyze_warps(&[16, 16], 32); // divergent branch: 2 serialized instructions, half lanes wasted each
    assert_eq!(r.executed_warp_instructions, 2); assert_eq!(r.active_lanes, 32); assert_eq!(r.wasted_lanes, 32);
    approx(r.lane_efficiency, 0.5);
    let r = analyze_warps(&[], 32); approx(r.lane_efficiency, 1.0); assert_eq!(r.executed_warp_instructions, 0);
    let r = analyze_warps(&[0, 0], 32); assert_eq!(r.executed_warp_instructions, 0); approx(r.lane_efficiency, 1.0);
    let r = analyze_warps(&[999], 32); assert_eq!(r.active_lanes, 32); // clamped
    let r = analyze_warps(&[4], 0); assert_eq!(r.executed_warp_instructions, 0); approx(r.lane_efficiency, 1.0);
}

#[test]
fn coalescing_perfect_vs_strided() {
    // 32 lanes x 4B contiguous, 128B transactions: one transaction per warp.
    let addrs: Vec<u64> = (0..32).map(|i| i * 4).collect();
    let r = analyze_coalescing(&addrs, 4, 128);
    assert_eq!(r.unique_transactions, 1); assert_eq!(r.transferred_bytes, 128); approx(r.efficiency, 1.0);
    // Strided by a full transaction: every lane own transaction.
    let addrs: Vec<u64> = (0..32).map(|i| i * 128).collect();
    let r = analyze_coalescing(&addrs, 4, 128);
    assert_eq!(r.unique_transactions, 32); approx(r.efficiency, 128.0 / (32.0 * 128.0));
    // Duplicate addresses collapse.
    let r = analyze_coalescing(&[0, 0, 64, 64], 4, 128);
    assert_eq!(r.unique_transactions, 1);
    let r = analyze_coalescing(&[], 4, 128); approx(r.efficiency, 1.0); assert_eq!(r.transferred_bytes, 0);
    let r = analyze_coalescing(&[0, 1], 4, 0); assert_eq!(r.unique_transactions, 2); // txn clamped to 1
}

#[test]
fn bank_conflicts() {
    // 32 lanes, stride 4B across 32 banks: no conflict.
    let addrs: Vec<u64> = (0..32).map(|i| i * 4).collect();
    let r = analyze_bank_conflicts(&addrs, 32, 4);
    assert_eq!(r.max_degree, 1); assert_eq!(r.access_cycles, 1); assert_eq!(r.extra_cycles, 0);
    // Same bank: 32-way conflict.
    let addrs: Vec<u64> = (0..32).map(|i| i * 128).collect();
    let r = analyze_bank_conflicts(&addrs, 32, 4);
    assert_eq!(r.max_degree, 32); assert_eq!(r.access_cycles, 32); assert_eq!(r.extra_cycles, 31);
    // 2-way broadcast pattern.
    let addrs: Vec<u64> = (0..32).map(|i| (i % 16) * 4).collect();
    let r = analyze_bank_conflicts(&addrs, 32, 4);
    assert_eq!(r.max_degree, 2);
    assert_eq!(analyze_bank_conflicts(&[], 32, 4).max_degree, 0);
    assert_eq!(analyze_bank_conflicts(&[0], 0, 4).max_degree, 0);
    assert_eq!(analyze_bank_conflicts(&[0], 32, 0).max_degree, 0);
}

#[test]
fn occupancy_limits() {
    let s = GpuSpec::example_gpu();
    approx(theoretical_occupancy(&s, 256, 0), 1.0); // 8 blocks x 8 warps = 64 max warps
    approx(theoretical_occupancy(&s, 2048, 0), 1.0);
    assert_eq!(theoretical_occupancy(&s, 0, 0), 0.0);
    // Shared-memory bound: half the SM shared memory per block -> 2 blocks -> 16/64 warps.
    let mut s2 = s.clone(); s2.shared_memory_per_sm_bytes = 100 * 1024;
    let occ = theoretical_occupancy(&s2, 256, 50 * 1024);
    approx(occ, 16.0 / 64.0);
    assert!(theoretical_occupancy(&s, 128, 1024) <= 1.0);
}

fn lcg_matrices(n: usize, seed: &mut u64) -> (Vec<f64>, Vec<f64>) {
    let mut next = || { *seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407); ((*seed >> 33) % 2000) as f64 / 100.0 - 10.0 };
    let a: Vec<f64> = (0..n * n).map(|_| next()).collect();
    let b: Vec<f64> = (0..n * n).map(|_| next()).collect();
    (a, b)
}

#[test]
fn matmul_tiled_matches_naive_all_shapes() {
    let mut seed = 42u64;
    for &(n, tile) in &[(1usize, 1usize), (1, 8), (2, 1), (3, 2), (5, 2), (5, 5), (5, 99), (8, 4), (13, 4), (16, 16), (17, 8), (0, 4)] {
        let (a, b) = lcg_matrices(n, &mut seed);
        let want = matmul_naive(&a, &b, n).unwrap();
        let got = matmul_tiled(&a, &b, n, tile).unwrap();
        assert_eq!(got.len(), want.len(), "n={n} tile={tile}");
        for (x, y) in got.iter().zip(&want) { assert!((x - y).abs() < 1e-6 * (1.0 + y.abs()), "n={n} tile={tile}: {x} vs {y}"); }
    }
    // Identity / known small case.
    let a = vec![1.0, 2.0, 3.0, 4.0]; let ident = vec![1.0, 0.0, 0.0, 1.0];
    assert_eq!(matmul_tiled(&a, &ident, 2, 1).unwrap(), a);
    assert_eq!(matmul_naive(&a, &ident, 2).unwrap(), a);
}

#[test]
fn matmul_error_cases() {
    assert!(matmul_naive(&[1.0], &[1.0, 2.0], 1).is_none());
    assert!(matmul_naive(&[1.0; 4], &[1.0; 4], 3).is_none());
    assert!(matmul_tiled(&[1.0; 4], &[1.0; 4], 2, 0).is_none());
    assert!(matmul_tiled(&[1.0; 3], &[1.0; 4], 2, 2).is_none());
    assert_eq!(matmul_naive(&[], &[], 0), Some(vec![]));
    assert_eq!(matmul_tiled(&[], &[], 0, 4), Some(vec![]));
}

#[test]
fn matmul_stats_tiled_raises_intensity() {
    for &n in &[8usize, 16, 32, 64, 100] {
        let naive = matmul_stats(n, None);
        let tiled = matmul_stats(n, Some(16));
        assert_eq!(naive.flops, tiled.flops);
        assert_eq!(naive.flops, 2 * (n as u64).pow(3));
        assert!(tiled.bytes_accessed < naive.bytes_accessed, "n={n}");
        assert!(tiled.intensity() > naive.intensity(), "n={n}");
    }
    // Tile >= n degenerates to one tile: loads 2*n^2 elems + n^2 stores = 24*n^2 bytes.
    let n = 8u64; let s = matmul_stats(8, Some(1000));
    assert_eq!(s.bytes_accessed, 24 * n * n);
    let s1 = matmul_stats(8, Some(1));
    assert_eq!(s1.bytes_accessed, matmul_stats(8, None).bytes_accessed); // tile 1 = naive traffic
    assert_eq!(matmul_stats(0, None).bytes_accessed, 0);
    assert_eq!(matmul_stats(8, Some(0)).bytes_accessed, 0);
    // Larger tile -> higher intensity than smaller tile.
    assert!(matmul_stats(128, Some(64)).intensity() > matmul_stats(128, Some(8)).intensity());
    // Roofline classification of naive vs tiled at teaching GPU.
    let gpu = GpuSpec::example_gpu();
    assert_eq!(matmul_stats(16, None).bound(&gpu), Bound::MemoryBound);
    assert_eq!(matmul_stats(4096, Some(256)).bound(&gpu), Bound::ComputeBound); // intensity ~ tile/8 = 32 > ridge 20
}
