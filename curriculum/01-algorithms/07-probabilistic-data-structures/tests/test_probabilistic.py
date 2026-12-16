import math
import unittest

from probabilistic import BloomFilter, CountMinSketch, HyperLogLog


class TestProbabilisticDataStructures(unittest.TestCase):
    def test_empty_states_and_invalid_arguments(self) -> None:
        with self.assertRaises(ValueError):
            BloomFilter(0)
        with self.assertRaises(ValueError):
            BloomFilter(-5)
        with self.assertRaises(ValueError):
            BloomFilter(100, fp_rate=0.0)
        with self.assertRaises(ValueError):
            BloomFilter(100, fp_rate=1.0)
        with self.assertRaises(ValueError):
            BloomFilter(100, fp_rate=-0.1)

        empty_bf = BloomFilter(100, fp_rate=0.01)
        self.assertNotIn("anything", empty_bf)
        self.assertEqual(empty_bf.estimated_fp_rate(), 0.0)

        with self.assertRaises(ValueError):
            CountMinSketch(epsilon=0.0, delta=0.01)
        with self.assertRaises(ValueError):
            CountMinSketch(epsilon=1.0, delta=0.01)
        with self.assertRaises(ValueError):
            CountMinSketch(epsilon=0.01, delta=0.0)
        with self.assertRaises(ValueError):
            CountMinSketch(epsilon=0.01, delta=1.0)

        empty_cms = CountMinSketch(epsilon=0.05, delta=0.01)
        self.assertEqual(empty_cms.estimate("missing"), 0)
        empty_cms.add("zero-count", count=0)
        self.assertEqual(empty_cms.estimate("zero-count"), 0)
        with self.assertRaises(ValueError):
            empty_cms.add("neg", count=-1)

        with self.assertRaises(ValueError):
            HyperLogLog(precision=3)
        with self.assertRaises(ValueError):
            HyperLogLog(precision=17)

        empty_hll = HyperLogLog(precision=6)
        self.assertEqual(empty_hll.precision, 6)
        self.assertEqual(empty_hll.count(), 0.0)

    def test_bloom_filter_zero_false_negatives_and_fp_bound(self) -> None:
        n = 5_000
        bf = BloomFilter(expected_items=n, fp_rate=0.01)
        inserted = [f"member-{i}" for i in range(n)]
        for item in inserted:
            bf.add(item)

        # Invariant: zero false negatives
        for item in inserted:
            self.assertIn(item, bf)

        # Empirical false-positive rate on 5,000 unseen keys should stay well below 2.5%
        probes = 5_000
        fps = sum(1 for i in range(probes) if f"absent-{i}" in bf)
        empirical_fp = fps / probes
        self.assertLess(empirical_fp, 0.025, f"empirical FP rate too high: {empirical_fp:.4f}")
        self.assertGreater(bf.estimated_fp_rate(), 0.0)
        self.assertLess(bf.estimated_fp_rate(), 0.03)
        # Sub-linear sizing aligned with optimal Bloom filter formula: ~9.585 bits/item
        self.assertGreater(bf.bit_size, n * 5)
        self.assertLess(bf.bit_size, n * 15)
        self.assertGreaterEqual(bf.num_hashes, 4)
        self.assertLessEqual(bf.num_hashes, 12)

        # Overfilling a tiny Bloom filter must yield non-zero false positives (exact set fails)
        tiny = BloomFilter(expected_items=50, fp_rate=0.2)
        self.assertLess(tiny.bit_size, 500)
        for i in range(500):
            tiny.add(f"fill-{i}")
        tiny_fps = sum(1 for i in range(200) if f"probe-{i}" in tiny)
        self.assertGreater(tiny_fps, 0)

    def test_count_min_sketch_bounds_conservative_update_and_merge(self) -> None:
        cms = CountMinSketch(epsilon=0.005, delta=0.01, conservative=False)
        cms_cu = CountMinSketch(epsilon=0.005, delta=0.01, conservative=True)
        self.assertGreaterEqual(cms.width, math.ceil(math.e / 0.005))
        self.assertLess(cms.width, 1_000)
        self.assertGreaterEqual(cms.depth, math.ceil(math.log(1.0 / 0.01)))
        self.assertLess(cms.depth, 10)

        exact: dict[str, int] = {}
        # Skewed stream: heavy hitters + long tail
        for _ in range(500):
            exact["hot-a"] = exact.get("hot-a", 0) + 1
            cms.add("hot-a")
            cms_cu.add("hot-a")
        for _ in range(200):
            exact["hot-b"] = exact.get("hot-b", 0) + 1
            cms.add("hot-b")
            cms_cu.add("hot-b")
        for i in range(1_500):
            k = f"tail-{i}"
            exact[k] = 1
            cms.add(k)
            cms_cu.add(k)

        # Invariant: CMS never underestimates true counts
        for k, true_cnt in list(exact.items())[:200] + [("hot-a", 500), ("hot-b", 200)]:
            self.assertGreaterEqual(cms.estimate(k), true_cnt)
            self.assertGreaterEqual(cms_cu.estimate(k), true_cnt)

        self.assertLess(abs(cms.estimate("hot-a") - 500), 30)
        self.assertLess(abs(cms_cu.estimate("hot-a") - 500), 30)

        # Tighter width (epsilon=0.05) on a skewed stream: conservative update strictly beats standard CMS,
        # and sub-linear table produces non-zero noise on unseen keys (exact dict would return 0).
        tight_std = CountMinSketch(epsilon=0.05, delta=0.01, conservative=False)
        tight_cu = CountMinSketch(epsilon=0.05, delta=0.01, conservative=True)
        self.assertLess(tight_std.width, 100)
        for _ in range(500):
            tight_std.add("heavy-1")
            tight_cu.add("heavy-1")
        for _ in range(250):
            tight_std.add("heavy-2")
            tight_cu.add("heavy-2")
        for i in range(2_000):
            k = f"skew-tail-{i}"
            tight_std.add(k)
            tight_cu.add(k)
        self.assertGreaterEqual(tight_std.estimate("heavy-1"), 500)
        self.assertGreaterEqual(tight_cu.estimate("heavy-1"), 500)
        std_err = sum(tight_std.estimate(f"unseen-{i}") for i in range(200))
        cu_err = sum(tight_cu.estimate(f"unseen-{i}") for i in range(200))
        self.assertGreater(std_err, 0)
        self.assertLess(cu_err, std_err)

        # Merge two disjoint sketches without mutating inputs
        s1 = CountMinSketch(epsilon=0.01, delta=0.01)
        s2 = CountMinSketch(epsilon=0.01, delta=0.01)
        s1.add("x", 40)
        s2.add("x", 60)
        s2.add("y", 25)
        s1_before = s1.estimate("x")
        s2_before = s2.estimate("x")
        merged = s1.merge(s2)
        self.assertEqual(s1.estimate("x"), s1_before)
        self.assertEqual(s1.estimate("y"), 0)
        self.assertEqual(s2.estimate("x"), s2_before)
        self.assertGreaterEqual(merged.estimate("x"), 100)
        self.assertLessEqual(merged.estimate("x"), 105)
        self.assertGreaterEqual(merged.estimate("y"), 25)

        # Dimension mismatch must raise ValueError
        with self.assertRaises(ValueError):
            s1.merge(CountMinSketch(epsilon=0.05, delta=0.01))
        with self.assertRaises(ValueError):
            s1.merge(CountMinSketch(epsilon=0.01, delta=0.001))

    def test_hyperloglog_cardinality_and_merge(self) -> None:
        # Small-m HyperLogLog (precision 4, 5, 6 -> m = 16, 32, 64)
        for p in (4, 5, 6):
            hll_small = HyperLogLog(precision=p)
            self.assertEqual(hll_small.precision, p)
            # LinearCounting regime (few items relative to m)
            for i in range(p * 2):
                hll_small.add(f"small-{i}")
            small_est = hll_small.count()
            self.assertGreater(small_est, 0.0)
            self.assertLess(abs(small_est - (p * 2)) / (p * 2), 0.5)

            # Large-stream regime: precision stays bounded and estimate tracks 5,000 items
            hll_big = HyperLogLog(precision=p)
            for i in range(5_000):
                hll_big.add(f"big-{i}")
            big_est = hll_big.count()
            self.assertLess(abs(big_est - 5_000) / 5_000, 0.6)
            self.assertNotEqual(round(big_est), 5_000)

        for true_n in (50, 500, 20_000):
            hll = HyperLogLog(precision=12)
            self.assertEqual(hll.precision, 12)
            for i in range(true_n):
                hll.add(f"user-{i}")
                if i % 3 == 0:
                    hll.add(f"user-{i}")  # duplicates must not inflate count
            est = hll.count()
            rel_err = abs(est - true_n) / true_n
            self.assertLess(rel_err, 0.10, f"HLL error too high for n={true_n}: est={est:.1f}")

        # Merge overlapping streams: [0..6000) U [4000..10000) -> 10,000 unique; non-mutating
        a = HyperLogLog(precision=12)
        b = HyperLogLog(precision=12)
        for i in range(6_000):
            a.add(i)
        for i in range(4_000, 10_000):
            b.add(i)
        a_before = a.count()
        b_before = b.count()
        union = a.merge(b)
        self.assertEqual(a.count(), a_before)
        self.assertEqual(b.count(), b_before)
        union_est = union.count()
        self.assertLess(abs(union_est - 10_000) / 10_000, 0.08)

        with self.assertRaises(ValueError):
            HyperLogLog(precision=4).merge(HyperLogLog(precision=6))


if __name__ == "__main__":
    unittest.main()
