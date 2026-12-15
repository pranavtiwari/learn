"""Tests for lesson 14-03: A/B testing & experimentation evaluator."""

import random
import statistics
import unittest

import abtest


class TestNormalHelpers(unittest.TestCase):
    def test_normal_cdf(self):
        self.assertAlmostEqual(abtest.normal_cdf(0.0), 0.5, places=12)
        self.assertAlmostEqual(abtest.normal_cdf(1.9599639845400536), 0.975, places=9)
        self.assertAlmostEqual(abtest.normal_cdf(-1.0), 1.0 - abtest.normal_cdf(1.0), places=12)

    def test_z_critical_two_sided(self):
        self.assertAlmostEqual(abtest.z_critical(0.05), 1.96, places=2)
        self.assertAlmostEqual(abtest.z_critical(0.05), 1.9599639845400536, places=9)

    def test_z_critical_one_sided(self):
        self.assertAlmostEqual(abtest.z_critical(0.05, two_sided=False), 1.6448536269514722, places=9)

    def test_z_critical_invalid_alpha(self):
        for bad in (0.0, 1.0, -0.1, 1.5):
            with self.assertRaises(ValueError):
                abtest.z_critical(bad)


class TestSampleSize(unittest.TestCase):
    def test_continuous_known(self):
        # ceil(2*10^2*(1.959964+0.841621)^2 / 1^2) = ceil(1569.7759...) = 1570
        self.assertEqual(abtest.required_sample_size_continuous(10.0, 1.0), 1570)

    def test_proportions_known(self):
        # p1=0.10, p2=0.12, pbar=0.11:
        # ceil((1.959964*sqrt(.22*.89)+0.841621*sqrt(.1*.9+.12*.88))^2/0.02^2)
        # = ceil(3840.847...) = 3841
        self.assertEqual(abtest.required_sample_size_proportions(0.10, 0.02), 3841)

    def test_continuous_validation(self):
        with self.assertRaises(ValueError):
            abtest.required_sample_size_continuous(0.0, 1.0)
        with self.assertRaises(ValueError):
            abtest.required_sample_size_continuous(10.0, 0.0)
        with self.assertRaises(ValueError):
            abtest.required_sample_size_continuous(10.0, -1.0)
        with self.assertRaises(ValueError):
            abtest.required_sample_size_continuous(10.0, 1.0, alpha=0.0)
        with self.assertRaises(ValueError):
            abtest.required_sample_size_continuous(10.0, 1.0, power=1.0)

    def test_proportions_validation(self):
        with self.assertRaises(ValueError):
            abtest.required_sample_size_proportions(0.0, 0.02)
        with self.assertRaises(ValueError):
            abtest.required_sample_size_proportions(0.99, 0.02)  # p2 >= 1
        with self.assertRaises(ValueError):
            abtest.required_sample_size_proportions(0.10, 0.02, power=0.0)

    def test_larger_mde_needs_fewer(self):
        self.assertLess(
            abtest.required_sample_size_continuous(10.0, 2.0),
            abtest.required_sample_size_continuous(10.0, 1.0),
        )


class TestWelchTTest(unittest.TestCase):
    def test_simple_known_values(self):
        # a=[1,2,3], b=[4,5,6]: means 2,5; vars 1,1; se=sqrt(2/3);
        # t=-3.6742..., df=4, two-sided p (t4) = 0.0213116...
        r = abtest.welch_t_test([1.0, 2.0, 3.0], [4.0, 5.0, 6.0])
        self.assertAlmostEqual(r.t_statistic, -3.6742346141747673, places=9)
        self.assertAlmostEqual(r.df, 4.0, places=9)
        self.assertAlmostEqual(r.p_value, 0.02131164112875673, places=9)

    def test_identical_samples(self):
        r = abtest.welch_t_test([1.0, 2.0, 3.0, 4.0], [1.0, 2.0, 3.0, 4.0])
        self.assertAlmostEqual(r.t_statistic, 0.0, places=12)
        self.assertAlmostEqual(r.p_value, 1.0, places=12)

    def test_same_distribution_not_significant(self):
        rng = random.Random(42)
        a = [rng.gauss(0.0, 1.0) for _ in range(30)]
        b = [rng.gauss(0.0, 1.0) for _ in range(30)]
        r = abtest.welch_t_test(a, b)
        self.assertGreater(r.p_value, 0.05)

    def test_shifted_significant_and_sign(self):
        rng = random.Random(42)
        a = [rng.gauss(0.0, 1.0) for _ in range(30)]
        b = [rng.gauss(0.0, 1.0) for _ in range(30)]
        b = [x + 5.0 for x in b]
        r = abtest.welch_t_test(a, b)
        self.assertLess(r.p_value, 0.001)
        self.assertLess(r.t_statistic, 0.0)  # a - b < 0

    def test_too_small_samples(self):
        with self.assertRaises(ValueError):
            abtest.welch_t_test([1.0], [1.0, 2.0])
        with self.assertRaises(ValueError):
            abtest.welch_t_test([1.0, 2.0], [])
        with self.assertRaises(ValueError):
            abtest.welch_t_test([], [])


class TestTwoProportionZ(unittest.TestCase):
    def test_known_difference(self):
        r = abtest.two_proportion_z_test(50, 100, 70, 100)
        self.assertLess(r.p_value, 0.01)
        self.assertLess(r.z_statistic, 0.0)
        self.assertAlmostEqual(r.z_statistic, -2.886751345948128, places=9)
        self.assertAlmostEqual(r.p_value, 0.003892417122778643, places=9)

    def test_equal_proportions(self):
        r = abtest.two_proportion_z_test(50, 100, 100, 200)
        self.assertAlmostEqual(r.z_statistic, 0.0, places=12)
        self.assertAlmostEqual(r.p_value, 1.0, places=12)

    def test_validation(self):
        with self.assertRaises(ValueError):
            abtest.two_proportion_z_test(50, 0, 70, 100)
        with self.assertRaises(ValueError):
            abtest.two_proportion_z_test(150, 100, 70, 100)
        with self.assertRaises(ValueError):
            abtest.two_proportion_z_test(-1, 100, 70, 100)


class TestSRM(unittest.TestCase):
    def test_balanced(self):
        r = abtest.srm_check([500, 500], [0.5, 0.5])
        self.assertAlmostEqual(r.chi_square, 0.0, places=12)
        self.assertEqual(r.df, 1)
        self.assertAlmostEqual(r.p_value, 1.0, places=9)

    def test_skewed(self):
        # chi2 = (100^2+100^2)/500 = 40 on df=1 -> p ~ 2.5e-10
        r = abtest.srm_check([600, 400], [0.5, 0.5])
        self.assertAlmostEqual(r.chi_square, 40.0, places=9)
        self.assertLess(r.p_value, 0.001)

    def test_three_categories_known(self):
        # chi2 = (10^2+0+10^2)/100 = 2 on df=2 -> upper tail = exp(-1) = 0.367879...
        r = abtest.srm_check([90, 100, 110], [1 / 3, 1 / 3, 1 / 3])
        self.assertAlmostEqual(r.chi_square, 2.0, places=9)
        self.assertEqual(r.df, 2)
        self.assertAlmostEqual(r.p_value, 0.36787944117144333, places=9)

    def test_validation(self):
        with self.assertRaises(ValueError):
            abtest.srm_check([500, 500], [0.5, 0.4])  # sums to 0.9
        with self.assertRaises(ValueError):
            abtest.srm_check([500], [1.0])  # < 2 categories
        with self.assertRaises(ValueError):
            abtest.srm_check([500, 500], [0.5])  # length mismatch
        with self.assertRaises(ValueError):
            abtest.srm_check([0, 0], [0.5, 0.5])  # zero total


class TestCUPED(unittest.TestCase):
    def _data(self):
        rng = random.Random(7)
        x = [rng.gauss(0.0, 1.0) for _ in range(200)]
        y = [2.0 * xi + rng.gauss(0.0, 0.3) for xi in x]
        return y, x

    def test_theta_recovers_slope(self):
        y, x = self._data()
        self.assertAlmostEqual(abtest.cuped_theta(y, x), 2.0, delta=0.15)

    def test_adjusted_variance_smaller(self):
        y, x = self._data()
        adjusted = abtest.cuped_adjust(y, x)
        self.assertEqual(len(adjusted), len(y))
        self.assertLess(statistics.variance(adjusted), statistics.variance(y))
        # Mean is preserved by the (x - mean(x)) centering.
        self.assertAlmostEqual(statistics.mean(adjusted), statistics.mean(y), places=9)

    def test_explicit_theta(self):
        y, x = [1.0, 2.0, 3.0], [10.0, 20.0, 30.0]
        # mean(x)=20, theta=0.1 -> y - 0.1*(x-20) = [2,2,2]
        self.assertEqual(abtest.cuped_adjust(y, x, theta=0.1), [2.0, 2.0, 2.0])

    def test_validation(self):
        with self.assertRaises(ValueError):
            abtest.cuped_theta([1.0, 2.0], [1.0])  # length mismatch
        with self.assertRaises(ValueError):
            abtest.cuped_theta([1.0], [1.0])  # < 2 observations
        with self.assertRaises(ValueError):
            abtest.cuped_theta([1.0, 2.0, 3.0], [5.0, 5.0, 5.0])  # zero variance
        with self.assertRaises(ValueError):
            abtest.cuped_adjust([1.0, 2.0], [5.0, 5.0])  # theta=None needs var > 0


class TestSequential(unittest.TestCase):
    def test_boundary_quarter(self):
        # z_{0.975} / sqrt(0.25) = 1.959964 / 0.5 = 3.919928
        self.assertAlmostEqual(abtest.obrien_fleming_boundary(0.05, 0.25), 3.92, places=2)
        self.assertAlmostEqual(
            abtest.obrien_fleming_boundary(0.05, 0.25), 3.919927969080107, places=9
        )
        self.assertAlmostEqual(abtest.obrien_fleming_boundary(0.05, 1.0), 1.9599639845400536, places=9)

    def test_peeking_not_stopped_early(self):
        # |z|=2.0 > 1.96 (naive threshold) but < 3.92 OBF boundary at t=0.25.
        self.assertFalse(abtest.sequential_has_stopped([2.0], [0.25]))
        self.assertFalse(abtest.sequential_has_stopped([-2.0], [0.25]))

    def test_stopped_at_end(self):
        self.assertTrue(abtest.sequential_has_stopped([2.0], [1.0]))

    def test_multiple_looks_any_crossing_stops(self):
        self.assertFalse(abtest.sequential_has_stopped([1.0, 2.0], [0.25, 0.5]))
        # boundary at t=0.5 is 1.959964/sqrt(0.5) = 2.7718; 3.0 crosses it.
        self.assertTrue(abtest.sequential_has_stopped([1.0, 3.0], [0.25, 0.5]))

    def test_validation(self):
        with self.assertRaises(ValueError):
            abtest.sequential_has_stopped([2.0], [0.25, 0.5])
        with self.assertRaises(ValueError):
            abtest.sequential_has_stopped([2.0], [0.0])
        with self.assertRaises(ValueError):
            abtest.sequential_has_stopped([2.0], [1.5])
        with self.assertRaises(ValueError):
            abtest.obrien_fleming_boundary(0.05, 0.0)
        with self.assertRaises(ValueError):
            abtest.obrien_fleming_boundary(0.05, 1.5)


if __name__ == "__main__":
    unittest.main()
