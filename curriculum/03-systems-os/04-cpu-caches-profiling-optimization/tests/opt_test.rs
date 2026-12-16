use optimization_lab::*;

fn lcg_data(n: usize, seed: u64) -> Vec<f64> {
    let mut s = seed;
    (0..n).map(|_| { s = s.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407); (((s >> 33) % 2000) as f64 - 1000.0) / 250.0 }).collect()
}
fn approx_eq(a: &[f64], b: &[f64]) {
    assert_eq!(a.len(), b.len());
    for (x, y) in a.iter().zip(b) { assert!((x - y).abs() < 1e-9, "{x} != {y}"); }
}

#[test]
fn matmul_correct_small_and_odd_sizes() {
    let a = vec![1.0, 2.0, 3.0, 4.0];
    let b = vec![5.0, 6.0, 7.0, 8.0];
    let mut c1 = Counters::new(); let mut c2 = Counters::new();
    assert_eq!(matmul_naive(&a, &b, 2, &mut c1), vec![19.0, 22.0, 43.0, 50.0]);
    approx_eq(&matmul_blocked(&a, &b, 2, 1, &mut c2), &[19.0, 22.0, 43.0, 50.0]);

    for n in [0usize, 1, 3, 17] {
        let a = lcg_data(n * n, 42 + n as u64);
        let b = lcg_data(n * n, 7 + n as u64);
        let (mut cn, mut cb) = (Counters::new(), Counters::new());
        let naive = matmul_naive(&a, &b, n, &mut cn);
        let blocked = matmul_blocked(&a, &b, n, 4, &mut cb);
        approx_eq(&naive, &blocked);
        assert_eq!(cn.allocations, 1);
    }
    // block larger than n and block 0 (=1) also correct
    let a = lcg_data(25, 99); let b = lcg_data(25, 5);
    let (mut c1, mut c2, mut c3) = (Counters::new(), Counters::new(), Counters::new());
    let expect = matmul_naive(&a, &b, 5, &mut c1);
    approx_eq(&matmul_blocked(&a, &b, 5, 64, &mut c2), &expect);
    approx_eq(&matmul_blocked(&a, &b, 5, 0, &mut c3), &expect);
}

#[test]
fn matmul_blocked_cache_miss_budget() {
    let n = 32;
    let a = lcg_data(n * n, 1234); let b = lcg_data(n * n, 5678);
    let (mut cn, mut cb) = (Counters::new(), Counters::new());
    _ = matmul_naive(&a, &b, n, &mut cn);
    _ = matmul_blocked(&a, &b, n, 8, &mut cb);
    assert!(cn.cache_misses > 20_000, "naive misses {}", cn.cache_misses);
    assert!(cb.cache_misses * 3 < cn.cache_misses, "blocked {} vs naive {}", cb.cache_misses, cn.cache_misses);
    assert!(cb.cache_hit_rate() > cn.cache_hit_rate());
    assert_eq!(cn.loads, 2 * 32 * 32 * 32);
}

#[test]
fn column_sums_correct_and_locality_budget() {
    let (rows, cols) = (32, 32);
    let a = lcg_data(rows * cols, 77);
    let (mut cn, mut cb) = (Counters::new(), Counters::new());
    let naive = column_sums_naive(&a, rows, cols, &mut cn);
    let blocked = column_sums_blocked(&a, rows, cols, 8, &mut cb);
    approx_eq(&naive, &blocked);
    assert!(cb.cache_misses * 4 < cn.cache_misses, "blocked {} naive {}", cb.cache_misses, cn.cache_misses);

    // non-square, odd sizes
    let a = lcg_data(7 * 5, 3);
    let mut c1 = Counters::new(); let mut c2 = Counters::new();
    approx_eq(&column_sums_naive(&a, 7, 5, &mut c1), &column_sums_blocked(&a, 7, 5, 3, &mut c2));
    // manual check
    let m = vec![1.0, 2.0, 3.0, 4.0, 5.0, 6.0];
    let mut c = Counters::new();
    assert_eq!(column_sums_naive(&m, 2, 3, &mut c), vec![5.0, 7.0, 9.0]);
    let mut c = Counters::new();
    assert_eq!(column_sums_naive(&[], 0, 0, &mut c), Vec::<f64>::new());
}

#[test]
fn branchless_clamp_same_result_no_predictor_damage() {
    // Alternating clamped / unclamped values: worst case for a predictor.
    let mut data = Vec::new();
    for _ in 0..100 { data.push(-100); data.push(0); data.push(100); data.push(0); }
    let (mut cn, mut cb) = (Counters::new(), Counters::new());
    let sn = sum_clamped_naive(&data, -10, 10, &mut cn);
    let sb = sum_clamped_branchless(&data, -10, 10, &mut cb);
    assert_eq!(sn, sb);
    assert_eq!(sn, 0);
    assert_eq!(cn.branches, data.len() as u64);
    assert!(cn.branch_mispredicts >= (data.len() as u64) - 1, "mispredicts {}", cn.branch_mispredicts);
    assert_eq!(cb.branches, 0);
    assert_eq!(cb.branch_mispredicts, 0);
    assert_eq!(cb.loads, cn.loads);

    // edges: empty, all in range, lo == hi, i64 extremes
    let mut c = Counters::new();
    assert_eq!(sum_clamped_branchless(&[], -5, 5, &mut c), 0);
    assert_eq!(sum_clamped_naive(&[1, 2, 3], -5, 5, &mut c), 6);
    let mut c2 = Counters::new();
    assert_eq!(sum_clamped_branchless(&[-9, 9, 0], 7, 7, &mut c2), 21);
    let mut c3 = Counters::new();
    assert_eq!(sum_clamped_branchless(&[i64::MIN, i64::MAX], -10, 10, &mut c3), 0);
}

#[test]
fn hash_join_matches_naive_with_duplicates() {
    let left = vec![(1u64, 10u64), (2, 20), (1, 11), (9, 90)];
    let right = vec![(1u64, 100u64), (2, 200), (1, 101)];
    let (mut cn, mut ci) = (Counters::new(), Counters::new());
    let naive = hash_join_naive(&left, &right, &mut cn);
    let indexed = hash_join_indexed(&left, &right, &mut ci);
    assert_eq!(naive, indexed);
    assert_eq!(naive, vec![(1, 10, 100), (1, 10, 101), (2, 20, 200), (1, 11, 100), (1, 11, 101)]);
    assert_eq!(cn.comparisons, 12); // 4 x 3 nested
    assert_eq!(ci.comparisons, 4);  // one probe per left row

    let mut c = Counters::new();
    assert!(hash_join_naive(&[], &right, &mut c).is_empty());
    assert!(hash_join_indexed(&left, &[], &mut c).is_empty());
    assert!(hash_join_indexed(&[(5, 5)], &[(6, 6)], &mut c).is_empty());
}

#[test]
fn arena_bump_allocation_semantics() {
    let mut arena = Arena::new(10);
    assert_eq!(arena.capacity(), 10); assert_eq!(arena.used(), 0); assert_eq!(arena.remaining(), 10);
    let h1 = arena.alloc(4).unwrap();
    let h2 = arena.alloc(3).unwrap();
    assert_eq!(h1, (0, 4)); assert_eq!(h2, (4, 3));
    assert!(arena.alloc(4).is_none()); // only 3 left
    assert_eq!(arena.alloc(0), Some((7, 0)));
    assert!(arena.write(h1, 2, 99));
    assert!(!arena.write(h1, 4, 1)); // index == len
    assert!(!arena.write((999, 1), 0, 1));
    assert_eq!(arena.read(h1, 2), Some(99));
    assert_eq!(arena.read(h1, 4), None);
    assert_eq!(arena.read(h2, 0), Some(0)); // freshly zeroed
    arena.reset();
    assert_eq!(arena.used(), 0);
    assert_eq!(arena.alloc(10), Some((0, 10)));
}

#[test]
fn build_index_naive_vs_arena_allocations_and_values() {
    let n = 12;
    let (mut cn, mut ca) = (Counters::new(), Counters::new());
    let naive = build_index_naive(n, &mut cn);
    assert_eq!(cn.allocations, n as u64);
    for i in 0..n { assert_eq!(naive[i], (0..i as u64).collect::<Vec<_>>()); }

    let total: usize = (0..n).sum();
    let mut arena = Arena::new(total);
    let handles = build_index_arena(n, &mut arena, &mut ca);
    assert_eq!(ca.allocations, 1);
    assert_eq!(arena.used(), total + 0); // bump cursor: empty row 0 advances 0
    for (i, &h) in handles.iter().enumerate() {
        assert_eq!(h.1, i);
        let row: Vec<u64> = (0..h.1).map(|k| arena.read(h, k).unwrap()).collect();
        assert_eq!(row, naive[i]);
    }
    assert_eq!(cn.stores, ca.stores);
}

#[test]
fn counters_hit_rate_and_accesses() {
    let mut c = Counters::new();
    assert_eq!(c.cache_hit_rate(), 0.0);
    assert_eq!(c.accesses(), 0);
    c.loads = 3; c.stores = 1; c.cache_hits = 3; c.cache_misses = 1;
    assert_eq!(c.accesses(), 4);
    assert!((c.cache_hit_rate() - 0.75).abs() < 1e-12);
}
