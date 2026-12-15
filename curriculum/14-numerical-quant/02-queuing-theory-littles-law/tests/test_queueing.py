"""Tests for Lesson 14-02: Queuing Theory & Little's Law."""

from __future__ import annotations

import unittest
from dataclasses import FrozenInstanceError

from queueing import (
    MM1KMetrics,
    MM1Metrics,
    MMkMetrics,
    SimResult,
    erlang_b,
    erlang_c,
    little_law_length,
    little_law_sojourn,
    mm1k_metrics,
    mm1_metrics,
    mmk_metrics,
    simulate_mmk,
)


class TestLittleLaw(unittest.TestCase):
    def test_length_exact(self) -> None:
        self.assertAlmostEqual(little_law_length(10.0, 0.5), 5.0)
        self.assertAlmostEqual(little_law_length(8.0, 0.5), 4.0)

    def test_sojourn_inverse_roundtrip(self) -> None:
        self.assertAlmostEqual(little_law_sojourn(5.0, 10.0), 0.5)
        length = little_law_length(12.0, 0.25)
        self.assertAlmostEqual(little_law_sojourn(length, 12.0), 0.25)

    def test_zero_is_allowed(self) -> None:
        self.assertEqual(little_law_length(10.0, 0.0), 0.0)
        self.assertEqual(little_law_sojourn(0.0, 10.0), 0.0)

    def test_validation(self) -> None:
        for bad_rate in (0.0, -1.0):
            with self.assertRaises(ValueError):
                little_law_length(bad_rate, 1.0)
            with self.assertRaises(ValueError):
                little_law_sojourn(1.0, bad_rate)
        with self.assertRaises(ValueError):
            little_law_length(10.0, -0.1)
        with self.assertRaises(ValueError):
            little_law_sojourn(-1.0, 10.0)


class TestMM1(unittest.TestCase):
    def test_known_values(self) -> None:
        m = mm1_metrics(8.0, 10.0)
        self.assertIsInstance(m, MM1Metrics)
        self.assertAlmostEqual(m.rho, 0.8)
        self.assertAlmostEqual(m.mean_in_system, 4.0)
        self.assertAlmostEqual(m.mean_in_queue, 3.2)
        self.assertAlmostEqual(m.mean_sojourn_sec, 0.5)
        self.assertAlmostEqual(m.mean_wait_sec, 0.4)
        self.assertAlmostEqual(m.prob_empty, 0.2)

    def test_little_law_consistent_with_mm1(self) -> None:
        m = mm1_metrics(8.0, 10.0)
        self.assertAlmostEqual(little_law_length(8.0, m.mean_sojourn_sec), m.mean_in_system)
        self.assertAlmostEqual(little_law_length(8.0, m.mean_wait_sec), m.mean_in_queue)

    def test_knee_delay_grows_near_rho_one(self) -> None:
        low = mm1_metrics(5.0, 10.0)
        high = mm1_metrics(9.0, 10.0)
        self.assertGreater(high.mean_sojourn_sec, low.mean_sojourn_sec)
        self.assertAlmostEqual(high.mean_in_system, 9.0)

    def test_unstable_raises(self) -> None:
        with self.assertRaises(ValueError):
            mm1_metrics(10.0, 10.0)
        with self.assertRaises(ValueError):
            mm1_metrics(11.0, 10.0)

    def test_nonpositive_rates_raise(self) -> None:
        for lam, mu in ((0.0, 10.0), (-1.0, 10.0), (8.0, 0.0), (8.0, -10.0)):
            with self.assertRaises(ValueError):
                mm1_metrics(lam, mu)

    def test_metrics_are_frozen(self) -> None:
        m = mm1_metrics(8.0, 10.0)
        with self.assertRaises(FrozenInstanceError):
            m.rho = 0.5  # type: ignore[misc]


class TestErlangBC(unittest.TestCase):
    def test_erlang_b_single_server(self) -> None:
        # B(1, A) = A / (1 + A)
        self.assertAlmostEqual(erlang_b(1, 4.0), 0.8)
        self.assertAlmostEqual(erlang_b(1, 1.0), 0.5)

    def test_erlang_b_zero_load(self) -> None:
        self.assertEqual(erlang_b(3, 0.0), 0.0)

    def test_erlang_b_decreases_with_servers(self) -> None:
        self.assertGreater(erlang_b(2, 3.0), erlang_b(5, 3.0))
        self.assertTrue(0.0 < erlang_b(5, 3.0) < 1.0)

    def test_erlang_b_validation(self) -> None:
        with self.assertRaises(ValueError):
            erlang_b(0, 1.0)
        with self.assertRaises(ValueError):
            erlang_b(2, -1.0)

    def test_erlang_c_single_server_equals_rho(self) -> None:
        # For k=1 an arrival waits iff the server is busy: C = rho = A.
        self.assertAlmostEqual(erlang_c(1, 0.8, 1.0), 0.8)
        self.assertAlmostEqual(erlang_c(1, 8.0, 10.0), 0.8)

    def test_erlang_c_in_unit_interval(self) -> None:
        c = erlang_c(4, 3.6, 1.0)
        self.assertTrue(0.0 < c < 1.0)
        self.assertAlmostEqual(c, 0.7877532642953626, places=9)

    def test_erlang_c_validation(self) -> None:
        with self.assertRaises(ValueError):
            erlang_c(0, 1.0, 1.0)
        with self.assertRaises(ValueError):
            erlang_c(2, 2.0, 1.0)  # A >= k unstable
        with self.assertRaises(ValueError):
            erlang_c(2, 3.0, 1.0)
        with self.assertRaises(ValueError):
            erlang_c(2, 0.0, 1.0)
        with self.assertRaises(ValueError):
            erlang_c(2, 1.0, 0.0)


class TestMMk(unittest.TestCase):
    def test_single_server_matches_mm1(self) -> None:
        pooled = mmk_metrics(1, 0.8, 1.0)
        single = mm1_metrics(0.8, 1.0)
        self.assertIsInstance(pooled, MMkMetrics)
        self.assertAlmostEqual(pooled.mean_wait_sec, single.mean_wait_sec)
        self.assertAlmostEqual(pooled.mean_in_system, single.mean_in_system)
        self.assertAlmostEqual(pooled.mean_in_queue, single.mean_in_queue)
        self.assertAlmostEqual(pooled.mean_sojourn_sec, single.mean_sojourn_sec)
        self.assertAlmostEqual(pooled.prob_wait, single.rho)
        self.assertAlmostEqual(pooled.utilization, single.rho)

    def test_pooling_benefit(self) -> None:
        pooled = mmk_metrics(4, 3.6, 1.0)
        separate = mm1_metrics(0.9, 1.0)  # four separate queues, total lambda 3.6
        self.assertAlmostEqual(pooled.utilization, 0.9)
        self.assertLess(pooled.mean_wait_sec, separate.mean_wait_sec)
        self.assertAlmostEqual(pooled.mean_in_queue, 3.6 * pooled.mean_wait_sec)
        self.assertAlmostEqual(pooled.mean_sojourn_sec, pooled.mean_wait_sec + 1.0)

    def test_validation(self) -> None:
        with self.assertRaises(ValueError):
            mmk_metrics(0, 1.0, 1.0)
        with self.assertRaises(ValueError):
            mmk_metrics(2, 2.0, 1.0)  # A >= k
        with self.assertRaises(ValueError):
            mmk_metrics(2, 0.0, 1.0)
        with self.assertRaises(ValueError):
            mmk_metrics(2, 1.0, -1.0)


class TestMM1K(unittest.TestCase):
    def test_prob_full_decreases_with_capacity(self) -> None:
        small = mm1k_metrics(8.0, 10.0, 2)
        large = mm1k_metrics(8.0, 10.0, 10)
        self.assertIsInstance(small, MM1KMetrics)
        self.assertGreater(small.prob_full, large.prob_full)
        self.assertTrue(0.0 < large.prob_full < 1.0)

    def test_effective_rate_below_arrival_rate(self) -> None:
        m = mm1k_metrics(8.0, 10.0, 5)
        self.assertLess(m.effective_arrival_rate, 8.0)
        self.assertAlmostEqual(m.effective_arrival_rate, 8.0 * (1.0 - m.prob_full))
        self.assertAlmostEqual(
            little_law_length(m.effective_arrival_rate, m.mean_sojourn_sec),
            m.mean_in_system,
        )

    def test_large_capacity_matches_mm1(self) -> None:
        finite = mm1k_metrics(8.0, 10.0, 100)
        infinite = mm1_metrics(8.0, 10.0)
        self.assertAlmostEqual(finite.mean_in_system, infinite.mean_in_system, places=5)
        self.assertAlmostEqual(finite.prob_full, 0.0, places=5)

    def test_rho_one_is_uniform(self) -> None:
        m = mm1k_metrics(10.0, 10.0, 4)
        self.assertAlmostEqual(m.prob_full, 0.2)
        self.assertAlmostEqual(m.mean_in_system, 2.0)
        self.assertAlmostEqual(m.effective_arrival_rate, 8.0)
        self.assertAlmostEqual(m.mean_sojourn_sec, 0.25)

    def test_rho_above_one_allowed(self) -> None:
        m = mm1k_metrics(12.0, 10.0, 5)
        self.assertTrue(0.0 < m.prob_full < 1.0)
        self.assertLess(m.effective_arrival_rate, 12.0)
        self.assertLessEqual(m.mean_in_system, 5.0)

    def test_validation(self) -> None:
        with self.assertRaises(ValueError):
            mm1k_metrics(8.0, 10.0, 0)
        with self.assertRaises(ValueError):
            mm1k_metrics(0.0, 10.0, 5)
        with self.assertRaises(ValueError):
            mm1k_metrics(8.0, 0.0, 5)


class TestSimulation(unittest.TestCase):
    def test_mm1_simulation_matches_analytic(self) -> None:
        analytic = mm1_metrics(0.8, 1.0)
        result = simulate_mmk(1, 0.8, 1.0, num_departures=30000, seed=7)
        self.assertIsInstance(result, SimResult)
        self.assertEqual(result.departures, 30000)
        self.assertGreaterEqual(result.arrivals, result.departures)
        self.assertGreater(result.duration_sec, 0.0)
        self.assertGreaterEqual(result.time_avg_queue, 0.0)
        self.assertGreaterEqual(result.mean_wait_sec, 0.0)
        self.assertLess(abs(result.mean_in_system - analytic.mean_in_system) / analytic.mean_in_system, 0.20)
        self.assertLess(abs(result.mean_wait_sec - analytic.mean_wait_sec) / analytic.mean_wait_sec, 0.25)

    def test_mmk_simulation_matches_analytic(self) -> None:
        analytic = mmk_metrics(2, 1.6, 1.0)
        result = simulate_mmk(2, 1.6, 1.0, num_departures=20000, seed=3)
        self.assertEqual(result.departures, 20000)
        self.assertGreater(result.duration_sec, 0.0)
        self.assertLess(abs(result.mean_in_system - analytic.mean_in_system) / analytic.mean_in_system, 0.25)
        self.assertLess(abs(result.mean_wait_sec - analytic.mean_wait_sec) / analytic.mean_wait_sec, 0.25)

    def test_simulation_is_deterministic_for_seed(self) -> None:
        first = simulate_mmk(2, 1.0, 1.0, num_departures=2000, seed=42)
        second = simulate_mmk(2, 1.0, 1.0, num_departures=2000, seed=42)
        self.assertEqual(first, second)

    def test_simulation_validation(self) -> None:
        with self.assertRaises(ValueError):
            simulate_mmk(1, 1.0, 1.0)  # rho = 1 unstable
        with self.assertRaises(ValueError):
            simulate_mmk(2, 2.5, 1.0)  # A >= k unstable
        with self.assertRaises(ValueError):
            simulate_mmk(0, 0.5, 1.0)
        with self.assertRaises(ValueError):
            simulate_mmk(1, 0.0, 1.0)
        with self.assertRaises(ValueError):
            simulate_mmk(1, 0.5, 0.0)
        with self.assertRaises(ValueError):
            simulate_mmk(1, 0.5, 1.0, num_departures=0)


if __name__ == "__main__":
    unittest.main()
