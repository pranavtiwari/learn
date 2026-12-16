"""Grading tests for lesson 14-04 (Monte Carlo & variance reduction)."""

from __future__ import annotations

import unittest

from montecarlo import (
    _mean_se,
    antithetic_estimate,
    bootstrap_ci,
    control_variate_estimate,
    expected_shortfall,
    importance_sampling_tail,
    naive_estimate,
    naive_tail_estimate,
    normal_sf,
    percentile,
    stratified_estimate,
    value_at_risk,
)


class TestMeanSE(unittest.TestCase):
    def test_mean_se_direct(self) -> None:
        with self.assertRaises(ValueError):
            _mean_se([])
        self.assertEqual(_mean_se([4.0]), (4.0, 0.0))
        mean, se = _mean_se([1.0, 3.0])
        self.assertAlmostEqual(mean, 2.0, places=12)
        self.assertAlmostEqual(se, 1.0, places=12)


class TestNaive(unittest.TestCase):
    def test_identity_uniform(self) -> None:
        est = naive_estimate(lambda r: r.random(), lambda x: x, 2000, seed=1)
        self.assertAlmostEqual(est.value, 0.5, delta=0.04)
        self.assertGreater(est.standard_error, 0.0)
        self.assertEqual(est.n, 2000)

    def test_standard_error_decays_like_one_over_sqrt_n(self) -> None:
        small = naive_estimate(lambda r: r.random(), lambda x: x, 100, seed=1)
        large = naive_estimate(lambda r: r.random(), lambda x: x, 10_000, seed=1)
        self.assertGreater(small.standard_error, large.standard_error)
        # 100x the samples -> ~10x smaller SE; assert a conservative >3x.
        self.assertGreater(small.standard_error / large.standard_error, 3.0)

    def test_n_validation_and_single_sample(self) -> None:
        with self.assertRaises(ValueError):
            naive_estimate(lambda r: r.random(), lambda x: x, 0, seed=1)
        single = naive_estimate(lambda r: r.random(), lambda x: x, 1, seed=1)
        self.assertEqual(single.n, 1)
        self.assertEqual(single.standard_error, 0.0)


class TestAntithetic(unittest.TestCase):
    def test_identity_payoff_is_exact(self) -> None:
        # f(u)=u: each pair averages (u + (1-u))/2 = 0.5 exactly.
        est = antithetic_estimate(lambda u: u, lambda u: u, 100, seed=1)
        self.assertAlmostEqual(est.value, 0.5, delta=1e-12)
        self.assertLess(est.standard_error, 1e-12)
        self.assertEqual(est.n, 100)  # n counts pairs

    def test_quadratic_payoff_beats_naive(self) -> None:
        anti = antithetic_estimate(lambda u: u, lambda u: u * u, 200, seed=1)
        naive = naive_estimate(lambda r: r.random(), lambda x: x * x, 400, seed=1)
        self.assertAlmostEqual(anti.value, 1.0 / 3.0, delta=0.04)
        self.assertLess(anti.standard_error, naive.standard_error)

    def test_validation(self) -> None:
        with self.assertRaises(ValueError):
            antithetic_estimate(lambda u: u, lambda u: u, 0, seed=1)


class TestControlVariate(unittest.TestCase):
    def test_perfect_control_is_constant(self) -> None:
        # payoff=3x, control=x with known mean 1.0 on U(0,2): beta=3,
        # adjusted = 3x - 3(x-1) = 3 exactly.
        est = control_variate_estimate(
            lambda r: r.uniform(0, 2),
            lambda x: x + 2 * x,
            lambda x: x,
            1.0,
            100,
            seed=1,
        )
        self.assertAlmostEqual(est.value, 3.0, delta=1e-9)
        self.assertLess(est.standard_error, 1e-9)

    def test_imperfect_control_reduces_variance(self) -> None:
        sampler = lambda r: r.gauss(0, 1)  # noqa: E731
        payoff = lambda x: x + 0.3 * x * x  # noqa: E731
        cv = control_variate_estimate(sampler, payoff, lambda x: x, 0.0, 2000, seed=1)
        naive = naive_estimate(sampler, payoff, 2000, seed=1)
        self.assertLess(cv.standard_error, naive.standard_error)
        self.assertAlmostEqual(cv.value, 0.3, delta=0.05)

    def test_zero_variance_control_falls_back(self) -> None:
        est = control_variate_estimate(
            lambda r: 2.0, lambda x: x, lambda x: 5.0, 5.0, 10, seed=1
        )
        self.assertAlmostEqual(est.value, 2.0, delta=1e-12)

    def test_constant_control_with_nonconstant_payoff_matches_naive(self) -> None:
        sampler = lambda r: r.random()  # noqa: E731
        payoff = lambda x: x * x  # noqa: E731
        naive = naive_estimate(sampler, payoff, 50, seed=7)
        cv_const = control_variate_estimate(
            sampler, payoff, lambda x: 5.0, 5.0, 50, seed=7
        )
        self.assertAlmostEqual(cv_const.value, naive.value, places=12)
        self.assertAlmostEqual(cv_const.standard_error, naive.standard_error, places=12)

        # Near-zero numerical noise in control also falls back to beta = 0
        cv_noisy_const = control_variate_estimate(
            sampler, payoff, lambda x: 1e6 + 1e-11 * x, 1e6, 50, seed=7
        )
        self.assertAlmostEqual(cv_noisy_const.value, naive.value, places=12)
        self.assertAlmostEqual(cv_noisy_const.standard_error, naive.standard_error, places=12)

    def test_validation(self) -> None:
        with self.assertRaises(ValueError):
            control_variate_estimate(
                lambda r: r.random(), lambda x: x, lambda x: x, 0.5, 0, seed=1
            )


class TestStratified(unittest.TestCase):
    def test_identity_uniform(self) -> None:
        est = stratified_estimate(lambda u: u, lambda u: u, 10, 20, seed=1)
        naive = naive_estimate(lambda r: r.random(), lambda x: x, 200, seed=1)
        self.assertAlmostEqual(est.value, 0.5, delta=0.04)
        self.assertEqual(est.n, 200)
        self.assertLess(est.standard_error, naive.standard_error)

    def test_single_sample_per_stratum_has_zero_se(self) -> None:
        est = stratified_estimate(lambda u: u, lambda u: u, 10, 1, seed=1)
        self.assertEqual(est.n, 10)
        self.assertEqual(est.standard_error, 0.0)  # var_s undefined -> no contrib

    def test_validation(self) -> None:
        with self.assertRaises(ValueError):
            stratified_estimate(lambda u: u, lambda u: u, 0, 20, seed=1)
        with self.assertRaises(ValueError):
            stratified_estimate(lambda u: u, lambda u: u, 10, 0, seed=1)


class TestPercentileAndBootstrap(unittest.TestCase):
    def test_percentile_linear_interpolation(self) -> None:
        self.assertEqual(percentile([0.0, 10.0], 0.25), 2.5)
        self.assertEqual(percentile([0.0, 10.0], 0.0), 0.0)
        self.assertEqual(percentile([0.0, 10.0], 1.0), 10.0)
        self.assertEqual(percentile([3.0], 0.5), 3.0)
        self.assertEqual(percentile([0.0, 10.0, 20.0], 0.5), 10.0)

    def test_percentile_validation(self) -> None:
        with self.assertRaises(ValueError):
            percentile([], 0.5)
        with self.assertRaises(ValueError):
            percentile([1.0], -0.1)
        with self.assertRaises(ValueError):
            percentile([1.0], 1.1)

    def test_bootstrap_ci_contains_sample_mean(self) -> None:
        data = [float(x) for x in range(11)]  # mean 5.0
        lo, hi = bootstrap_ci(data, n_boot=1000, seed=0)
        self.assertLess(lo, 5.0)
        self.assertGreater(hi, 5.0)
        self.assertLess(lo, hi)

    def test_bootstrap_ci_custom_statistic_and_validation(self) -> None:
        lo, hi = bootstrap_ci([1.0, 2.0, 3.0], statistic=max, n_boot=100, seed=0)
        self.assertLessEqual(lo, hi)
        with self.assertRaises(ValueError):
            bootstrap_ci([], n_boot=10, seed=0)
        with self.assertRaises(ValueError):
            bootstrap_ci([1.0], n_boot=0, seed=0)
        with self.assertRaises(ValueError):
            bootstrap_ci([1.0], n_boot=10, seed=0, alpha=0.0)
        with self.assertRaises(ValueError):
            bootstrap_ci([1.0], n_boot=10, seed=0, alpha=1.0)


class TestVaRAndShortfall(unittest.TestCase):
    def setUp(self) -> None:
        self.losses = [float(i) for i in range(1, 101)]  # 1..100

    def test_var_nearest_rank(self) -> None:
        # ceil(0.95*100)-1 = 94 -> 95th smallest value = 95.
        self.assertEqual(value_at_risk(self.losses, 0.95), 95.0)
        self.assertEqual(value_at_risk(self.losses), 95.0)
        # IEEE-754 float trap: 0.14 * 100 == 14.000000000000002 -> must still yield 14.0
        self.assertEqual(value_at_risk(self.losses, 0.14), 14.0)

    def test_expected_shortfall(self) -> None:
        # mean of losses >= 95 -> (95+96+97+98+99+100)/6 = 97.5
        self.assertAlmostEqual(expected_shortfall(self.losses, 0.95), 97.5)

    def test_unsorted_var_and_expected_shortfall(self) -> None:
        unsorted = list(reversed(self.losses))
        self.assertEqual(value_at_risk(unsorted, 0.95), 95.0)
        self.assertEqual(value_at_risk(unsorted, 0.14), 14.0)
        self.assertAlmostEqual(expected_shortfall(unsorted, 0.95), 97.5)

    def test_validation(self) -> None:
        with self.assertRaises(ValueError):
            value_at_risk([], 0.95)
        with self.assertRaises(ValueError):
            value_at_risk(self.losses, 0.0)
        with self.assertRaises(ValueError):
            value_at_risk(self.losses, 1.0)
        with self.assertRaises(ValueError):
            expected_shortfall([], 0.95)


class TestTailEstimation(unittest.TestCase):
    def test_normal_sf(self) -> None:
        self.assertAlmostEqual(normal_sf(0.0), 0.5, delta=1e-12)
        self.assertAlmostEqual(normal_sf(3.0), 0.0013498980316300957, delta=1e-12)

    def test_importance_sampling_tail(self) -> None:
        true = normal_sf(3.0)
        est = importance_sampling_tail(3.0, 0.0, 1.0, 4000, seed=3)
        naive = naive_tail_estimate(3.0, 0.0, 1.0, 4000, seed=3)
        self.assertGreaterEqual(est.value, 0.5 * true)
        self.assertLessEqual(est.value, 2.0 * true)
        self.assertGreater(est.standard_error, 0.0)
        self.assertLess(est.standard_error, est.value)  # relative SE < 1
        self.assertLess(est.standard_error, naive.standard_error)
        self.assertEqual(est.n, 4000)

        # Rare 5-sigma tail where naive MC sees 0 hits in 4000 draws
        true5 = normal_sf(5.0)
        est5 = importance_sampling_tail(5.0, 0.0, 1.0, 4000, seed=3)
        self.assertAlmostEqual(est5.value, true5, delta=0.25 * true5)
        self.assertLess(est5.standard_error, 0.2 * est5.value)

        # Threshold below mean clamps default shift to 0 (equals naive, no variance inflation)
        est_below = importance_sampling_tail(-1.0, 0.0, 1.0, 4000, seed=3)
        naive_below = naive_tail_estimate(-1.0, 0.0, 1.0, 4000, seed=3)
        self.assertAlmostEqual(est_below.value, naive_below.value, places=12)
        self.assertAlmostEqual(est_below.standard_error, naive_below.standard_error, places=12)

    def test_naive_tail_runs(self) -> None:
        est = naive_tail_estimate(3.0, 0.0, 1.0, 4000, seed=3)
        self.assertEqual(est.n, 4000)
        self.assertGreaterEqual(est.value, 0.0)
        self.assertLessEqual(est.value, 0.01)

    def test_tail_validation(self) -> None:
        with self.assertRaises(ValueError):
            naive_tail_estimate(3.0, 0.0, 1.0, 0, seed=3)
        with self.assertRaises(ValueError):
            naive_tail_estimate(3.0, 0.0, -1.0, 100, seed=3)
        with self.assertRaises(ValueError):
            importance_sampling_tail(3.0, 0.0, 1.0, 0, seed=3)
        with self.assertRaises(ValueError):
            importance_sampling_tail(3.0, 0.0, 0.0, 100, seed=3)


if __name__ == "__main__":
    unittest.main()
