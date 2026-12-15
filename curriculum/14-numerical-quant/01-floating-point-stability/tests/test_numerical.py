import math
import unittest

from numerical import (
    WelfordStats,
    cross_entropy_loss,
    ieee754_parts,
    kahan_sum,
    log_sum_exp,
    stable_log_softmax,
    stable_softmax,
)


class TestNumericalStability(unittest.TestCase):
    def test_ieee754_parts(self) -> None:
        self.assertEqual(ieee754_parts(0.0), (0, 0, 0))
        self.assertEqual(ieee754_parts(-0.0), (1, 0, 0))
        self.assertEqual(ieee754_parts(1.0), (0, 1023, 0))
        self.assertEqual(ieee754_parts(-2.5), (1, 1024, 1 << 50))
        self.assertEqual(ieee754_parts(float("inf")), (0, 2047, 0))
        s, e, m = ieee754_parts(0.1)
        self.assertEqual(s, 0)
        self.assertEqual(e, 1019)
        self.assertNotEqual(m, 0)

    def test_kahan_sum_avoids_absorption(self) -> None:
        values = [1e8] + [1e-8] * 100_000
        expected = 1e8 + 1e-3
        got = kahan_sum(values)
        self.assertLess(abs(got - expected), 1e-11)

    def test_welford_catastrophic_cancellation_and_merge(self) -> None:
        # Large offset 1e9 causes naive sum-of-squares formula to suffer catastrophic cancellation
        data = [1e9 + 1.0, 1e9 + 2.0, 1e9 + 3.0, 1e9 + 4.0]
        stats = WelfordStats()
        for x in data:
            stats.update(x)

        self.assertAlmostEqual(stats.mean, 1e9 + 2.5, places=9)
        self.assertAlmostEqual(stats.variance(ddof=0), 1.25, places=9)
        self.assertAlmostEqual(stats.variance(ddof=1), 5.0 / 3.0, places=9)
        self.assertAlmostEqual(stats.stddev(ddof=0), math.sqrt(1.25), places=9)

        # Parallel Chan merge must match single-pass result without mutating inputs
        left = WelfordStats()
        right = WelfordStats()
        for x in data[:2]:
            left.update(x)
        for x in data[2:]:
            right.update(x)

        merged = left.merge(right)
        self.assertEqual(left.count, 2)
        self.assertEqual(right.count, 2)
        self.assertEqual(merged.count, 4)
        self.assertAlmostEqual(merged.mean, stats.mean, places=9)
        self.assertAlmostEqual(merged.variance(ddof=1), stats.variance(ddof=1), places=9)

        # Merging with empty stats
        empty = WelfordStats()
        self.assertAlmostEqual(empty.merge(stats).variance(0), 1.25, places=9)
        self.assertAlmostEqual(stats.merge(empty).variance(0), 1.25, places=9)

        with self.assertRaises(ValueError):
            empty.variance()
        with self.assertRaises(ValueError):
            w1 = WelfordStats()
            w1.update(5.0)
            w1.variance(ddof=1)

    def test_log_sum_exp_softmax_and_cross_entropy(self) -> None:
        # Extreme positive logits (naive exp overflows at ~709.78)
        big = [1000.0, 1001.0, 1002.0]
        lse_big = log_sum_exp(big)
        self.assertTrue(math.isfinite(lse_big))
        self.assertAlmostEqual(lse_big, 1002.0 + math.log(math.exp(-2.0) + math.exp(-1.0) + 1.0), places=9)

        probs_big = stable_softmax(big)
        self.assertAlmostEqual(sum(probs_big), 1.0, places=12)
        self.assertAlmostEqual(probs_big[2], 1.0 / (1.0 + math.exp(-1.0) + math.exp(-2.0)), places=12)

        # Extreme negative logits (naive exp underflows to 0 -> 0/0 NaN)
        small = [-1002.0, -1001.0, -1000.0]
        self.assertAlmostEqual(log_sum_exp(small), lse_big - 2002.0, places=9)
        self.assertEqual(stable_softmax(small), probs_big)

        # Log-softmax preserves exact log-probability without underflowing to -inf
        log_probs = stable_log_softmax([0.0, -1000.0])
        self.assertAlmostEqual(log_probs[0], 0.0, places=12)
        self.assertAlmostEqual(log_probs[1], -1000.0, places=9)

        # Cross-entropy loss
        self.assertAlmostEqual(cross_entropy_loss([0.0, -1000.0], 1), 1000.0, places=9)
        self.assertAlmostEqual(cross_entropy_loss([2.0, 2.0], 0), math.log(2.0), places=12)

        # Infinity handling
        self.assertEqual(log_sum_exp([float("-inf"), 0.0]), 0.0)
        self.assertEqual(log_sum_exp([float("-inf"), float("-inf")]), float("-inf"))
        self.assertEqual(log_sum_exp([1.0, float("inf")]), float("inf"))

        with self.assertRaises(ValueError):
            log_sum_exp([])
        with self.assertRaises(ValueError):
            stable_softmax([])
        with self.assertRaises(IndexError):
            cross_entropy_loss([1.0, 2.0], 2)


if __name__ == "__main__":
    unittest.main()
