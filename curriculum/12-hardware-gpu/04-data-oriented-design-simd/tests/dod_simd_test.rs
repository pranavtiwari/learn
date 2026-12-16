use dod_simd::*;

struct Rng(u64);

impl Rng {
    fn new(seed: u64) -> Self {
        Self(seed)
    }

    fn next_u64(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9e37_79b9_7f4a_7c15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        z ^ (z >> 31)
    }

    fn next_f32(&mut self) -> f32 {
        let bits = (self.next_u64() >> 40) as u32; // 24-bit int
        (bits as f32 / (1u32 << 24) as f32) * 20.0 - 10.0
    }
}

fn make_particles(seed: u64, count: usize) -> Vec<ParticleAoS> {
    let mut rng = Rng::new(seed);
    (0..count)
        .map(|i| ParticleAoS {
            id: (i as u64) * 10 + 1,
            x: rng.next_f32(),
            y: rng.next_f32(),
            z: rng.next_f32(),
            vx: rng.next_f32(),
            vy: rng.next_f32(),
            vz: rng.next_f32(),
            mass: rng.next_f32().abs() + 0.1,
            tag: (rng.next_u64() % 5) as u32,
            active: (rng.next_u64() & 1) == 0,
            payload: [(i & 0xFF) as u8; 23],
        })
        .collect()
}

#[test]
fn layout_sizes_and_soa_roundtrip() {
    assert_eq!(CACHE_LINE_BYTES, 64);
    assert_eq!(SIMD_LANES_F32, 8);
    assert_eq!(std::mem::size_of::<ParticleAoS>(), 64);

    let mut empty = ParticlesSoA::new();
    assert!(empty.is_empty());
    assert_eq!(empty.len(), 0);
    assert!(empty.is_consistent());
    assert_eq!(empty.to_aos(), Vec::new());

    empty.x.push(1.0);
    assert!(!empty.is_consistent());

    let aos = make_particles(0x1204_0001, 37);
    let soa = ParticlesSoA::from_aos(&aos);
    assert_eq!(soa.len(), 37);
    assert!(!soa.is_empty());
    assert!(soa.is_consistent());
    assert_eq!(soa.to_aos(), aos);
}

#[test]
fn cache_line_simulation_and_aos_vs_soa_reports() {
    // Degenerate inputs
    assert_eq!(simulate_cache_lines(0, 0, 4, 4, 64), 0);
    assert_eq!(simulate_cache_lines(0, 10, 4, 0, 64), 0);
    assert_eq!(simulate_cache_lines(0, 10, 4, 4, 0), 0);

    // Zero stride touches only the lines covered by the single element
    assert_eq!(simulate_cache_lines(0, 100, 0, 4, 64), 1);
    assert_eq!(simulate_cache_lines(62, 100, 0, 4, 64), 2);

    // 16 contiguous 4-byte floats aligned to 64 bytes fit in exactly 1 cache line
    assert_eq!(simulate_cache_lines(128, 16, 4, 4, 64), 1);
    // 16 elements with 64-byte stride touch 16 distinct cache lines
    assert_eq!(simulate_cache_lines(128, 16, 64, 4, 64), 16);

    // Empty slice reports
    let empty_aos: Vec<ParticleAoS> = Vec::new();
    let r_empty = analyze_aos_scan(&empty_aos, 4);
    assert_eq!(r_empty.cache_lines_touched, 0);
    assert_eq!(r_empty.utilization, 1.0);
    let r_empty_soa = analyze_soa_scan(&[]);
    assert_eq!(r_empty_soa.cache_lines_touched, 0);
    assert_eq!(r_empty_soa.utilization, 1.0);

    // 1024 particles scanning a single 4-byte field (`x`)
    let aos = make_particles(0x1204_0002, 1024);
    let soa = ParticlesSoA::from_aos(&aos);
    let aos_rep = analyze_aos_scan(&aos, 4);
    let soa_rep = analyze_soa_scan(&soa.x);

    assert_eq!(aos_rep.elements, 1024);
    assert_eq!(aos_rep.stride_bytes, 64);
    assert_eq!(aos_rep.useful_bytes, 4096);
    assert!(aos_rep.cache_lines_touched >= 1024);
    assert!(aos_rep.utilization <= 0.10);

    assert_eq!(soa_rep.elements, 1024);
    assert_eq!(soa_rep.stride_bytes, 4);
    assert_eq!(soa_rep.useful_bytes, 4096);
    assert!(soa_rep.cache_lines_touched <= 65);
    assert!(soa_rep.utilization >= 0.95);
    assert!(soa_rep.cache_lines_touched * 15 <= aos_rep.cache_lines_touched);
}

#[test]
fn aligned_split_and_dot_product_equivalence() {
    assert_eq!(dot_scalar(&[1.0, 2.0], &[3.0]), None);
    assert_eq!(dot_simd_chunked(&[1.0, 2.0], &[3.0]), None);
    assert_eq!(dot_scalar(&[], &[]), Some(0.0));
    assert_eq!(dot_simd_chunked(&[], &[]), Some(0.0));

    // Exact integer checks across tail boundaries 0..=35
    for n in 0..=35 {
        let a: Vec<f32> = (1..=n).map(|k| k as f32).collect();
        let b: Vec<f32> = (1..=n).map(|k| ((k % 5) as f32) - 2.0).collect();
        let expected = dot_scalar(&a, &b).unwrap();
        let got = dot_simd_chunked(&a, &b).unwrap();
        assert_eq!(got, expected, "mismatch at len {n}");
    }

    // Alignment split invariants on unaligned subslice
    let backing = vec![1.0f32; 43];
    for start in 0..=9 {
        let sub = &backing[start..];
        let (head, mid, tail) = split_simd_aligned(sub);
        assert_eq!(head.len() + mid.len() + tail.len(), sub.len());
        assert_eq!(mid.len() % SIMD_LANES_F32, 0);
        if !mid.is_empty() {
            assert_eq!(
                (mid.as_ptr() as usize) % (SIMD_LANES_F32 * std::mem::size_of::<f32>()),
                0
            );
        }
    }

    // Seeded randomized dot-product equivalence against f64 reference
    let mut rng = Rng::new(0x1204_0003);
    for len in [1usize, 7, 8, 9, 31, 64, 257, 1029] {
        let a: Vec<f32> = (0..len).map(|_| rng.next_f32()).collect();
        let b: Vec<f32> = (0..len).map(|_| rng.next_f32()).collect();
        let ref64: f64 = a.iter().zip(&b).map(|(&x, &y)| (x as f64) * (y as f64)).sum();
        let scalar = dot_scalar(&a, &b).unwrap();
        let simd = dot_simd_chunked(&a, &b).unwrap();
        assert!(
            (simd as f64 - ref64).abs() < 1e-2,
            "simd {simd} vs ref64 {ref64} at len {len}"
        );
        assert!(
            (simd - scalar).abs() < 1e-2,
            "simd {simd} vs scalar {scalar} at len {len}"
        );
    }
}

#[test]
fn scan_filter_and_simulation_equivalence() {
    let mut rng = Rng::new(0x1204_0004);
    for len in 0..=67 {
        let mut vals: Vec<f32> = (0..len).map(|_| rng.next_f32()).collect();
        if len > 5 {
            vals[3] = f32::NAN;
        }
        for start in [0usize, 1usize].into_iter().filter(|&s| s <= vals.len()) {
            let sub = &vals[start..];
            let s_cnt = scan_count_gt_scalar(sub, 1.5);
            let v_cnt = scan_count_gt_simd(sub, 1.5);
            assert_eq!(v_cnt, s_cnt, "scan count mismatch at len={len}, start={start}");
            let idx = filter_indices_above(sub, 1.5);
            assert_eq!(idx.len(), s_cnt);
            for &i in &idx {
                assert!(sub[i] > 1.5);
            }
        }
    }

    // AoS vs SoA filter and physics step equivalence
    let mut aos = make_particles(0x1204_0005, 519);
    let mut soa = ParticlesSoA::from_aos(&aos);

    for tag in 0..5u32 {
        assert_eq!(
            filter_active_tagged_soa(&soa, tag),
            filter_active_tagged_aos(&aos, tag)
        );
    }

    for dt in [0.016f32, 0.033f32, 0.25f32] {
        step_aos(&mut aos, dt);
        step_soa(&mut soa, dt);
        assert_eq!(soa.to_aos(), aos);
    }
}
