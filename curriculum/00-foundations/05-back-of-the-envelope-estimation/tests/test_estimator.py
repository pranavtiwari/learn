"""Tests for Lesson 00-05: estimator."""

from __future__ import annotations

import unittest

from estimator import (
    JEFF_DEAN_LATENCY_NS,
    avg_qps,
    capacity_report,
    egress_bits_per_sec,
    fmt_bytes,
    iops_needed,
    little_law_latency,
    little_law_length,
    max_qps_for_bandwidth,
    mm1_mean_response_sec,
    peak_qps,
    required_concurrency,
    storage_bytes,
    writes_per_sec_for_fsyncs,
)


class TestConstants(unittest.TestCase):
    def test_exact_values(self):
        self.assertEqual(JEFF_DEAN_LATENCY_NS["l1_cache"], 1)
        self.assertEqual(JEFF_DEAN_LATENCY_NS["l2_cache"], 4)
        self.assertEqual(JEFF_DEAN_LATENCY_NS["main_memory"], 100)
        self.assertEqual(JEFF_DEAN_LATENCY_NS["ssd_random_read"], 100_000)
        self.assertEqual(JEFF_DEAN_LATENCY_NS["disk_seek"], 10_000_000)
        self.assertEqual(JEFF_DEAN_LATENCY_NS["same_datacenter_rtt"], 500_000)
        self.assertEqual(JEFF_DEAN_LATENCY_NS["cross_continent_rtt"], 150_000_000)

    def test_ordering(self):
        d = JEFF_DEAN_LATENCY_NS
        self.assertLess(d["l1_cache"], d["l2_cache"])
        self.assertLess(d["l2_cache"], d["main_memory"])
        self.assertLess(d["main_memory"], d["ssd_random_read"])
        self.assertLess(d["ssd_random_read"], d["disk_seek"])
        self.assertLess(d["disk_seek"], d["cross_continent_rtt"])
        self.assertLess(d["ssd_random_read"], d["same_datacenter_rtt"] + d["disk_seek"])

    def test_keys_and_types(self):
        self.assertEqual(
            set(JEFF_DEAN_LATENCY_NS),
            {
                "l1_cache", "l2_cache", "main_memory", "ssd_random_read",
                "disk_seek", "same_datacenter_rtt", "cross_continent_rtt",
            },
        )
        for v in JEFF_DEAN_LATENCY_NS.values():
            self.assertIsInstance(v, int)


class TestLittleLaw(unittest.TestCase):
    def test_length_exact(self):
        self.assertAlmostEqual(little_law_length(1000, 0.1), 100.0)
        self.assertAlmostEqual(little_law_length(10, 2.0), 20.0)
        self.assertAlmostEqual(little_law_length(0, 5.0), 0.0)

    def test_latency_inverse(self):
        self.assertAlmostEqual(little_law_latency(100, 1000), 0.1)
        self.assertAlmostEqual(
            little_law_latency(little_law_length(500, 0.2), 500), 0.2
        )

    def test_required_concurrency_matches_length(self):
        self.assertAlmostEqual(required_concurrency(2000, 0.05), 100.0)
        self.assertAlmostEqual(
            required_concurrency(123, 0.3), little_law_length(123, 0.3)
        )

    def test_validation(self):
        with self.assertRaises(ValueError):
            little_law_length(-1, 0.1)
        with self.assertRaises(ValueError):
            little_law_length(1, -0.1)
        with self.assertRaises(ValueError):
            little_law_latency(10, 0)
        with self.assertRaises(ValueError):
            little_law_latency(-1, 10)
        with self.assertRaises(ValueError):
            little_law_latency(10, -5)


class TestQPS(unittest.TestCase):
    def test_avg_exact(self):
        # 86400 users * 1 req/day / 86400 s = 1 QPS
        self.assertAlmostEqual(avg_qps(86400, 1), 1.0)
        self.assertAlmostEqual(avg_qps(86400, 10), 10.0)
        self.assertAlmostEqual(avg_qps(1_000_000, 1), 1_000_000 / 86400)

    def test_peak_is_avg_times_factor(self):
        self.assertAlmostEqual(peak_qps(86400, 1), 1.0)
        self.assertAlmostEqual(peak_qps(86400, 1, 3.0), 3.0)
        self.assertAlmostEqual(
            peak_qps(10000, 20, 2.5), avg_qps(10000, 20) * 2.5
        )

    def test_validation(self):
        with self.assertRaises(ValueError):
            peak_qps(0, 1)
        with self.assertRaises(ValueError):
            peak_qps(-5, 1)
        with self.assertRaises(ValueError):
            peak_qps(100, 0)
        with self.assertRaises(ValueError):
            peak_qps(100, -1)
        with self.assertRaises(ValueError):
            peak_qps(100, 1, 0.5)
        with self.assertRaises(ValueError):
            peak_qps(100, 1, 0)


class TestMM1(unittest.TestCase):
    def test_rho_point_nine_is_ten_x(self):
        self.assertAlmostEqual(mm1_mean_response_sec(0.01, 0.9), 0.1)
        self.assertAlmostEqual(mm1_mean_response_sec(0.01, 0.9), 10 * 0.01)

    def test_rho_zero_and_half(self):
        self.assertAlmostEqual(mm1_mean_response_sec(0.02, 0.0), 0.02)
        self.assertAlmostEqual(mm1_mean_response_sec(0.02, 0.5), 0.04)

    def test_validation(self):
        for bad_rho in (1.0, 1.5, -0.1):
            with self.assertRaises(ValueError):
                mm1_mean_response_sec(0.01, bad_rho)
        with self.assertRaises(ValueError):
            mm1_mean_response_sec(0, 0.5)
        with self.assertRaises(ValueError):
            mm1_mean_response_sec(-1, 0.5)


class TestStorage(unittest.TestCase):
    def test_exact_and_replicas(self):
        self.assertEqual(storage_bytes(100, 10, 7), 7000)
        self.assertEqual(storage_bytes(100, 10, 7, replicas=3), 21000)
        self.assertEqual(storage_bytes(100, 10, 7, replicas=3, overhead_factor=1.5), 31500)

    def test_ceil(self):
        # 3 bytes * 1/day * 1 day * 1.5 overhead = 4.5 -> 5
        self.assertEqual(storage_bytes(3, 1, 1, overhead_factor=1.5), 5)
        self.assertEqual(storage_bytes(101, 1, 1, overhead_factor=1.01), 103)

    def test_returns_int(self):
        self.assertIsInstance(storage_bytes(10, 2.5, 3), int)

    def test_validation(self):
        with self.assertRaises(ValueError):
            storage_bytes(0, 1, 1)
        with self.assertRaises(ValueError):
            storage_bytes(1, 0, 1)
        with self.assertRaises(ValueError):
            storage_bytes(1, 1, 0)
        with self.assertRaises(ValueError):
            storage_bytes(1, 1, 1, replicas=0)
        with self.assertRaises(ValueError):
            storage_bytes(1, 1, 1, overhead_factor=0)
        with self.assertRaises(ValueError):
            storage_bytes(1, 1, 1, overhead_factor=-1)


class TestBandwidth(unittest.TestCase):
    def test_egress_exact(self):
        self.assertAlmostEqual(egress_bits_per_sec(1000, 1024), 1000 * 1024 * 8)
        self.assertAlmostEqual(egress_bits_per_sec(0, 1024), 0.0)

    def test_max_qps_inverse_relation(self):
        link = 1_000_000_000  # 1 Gbps
        qps = max_qps_for_bandwidth(link, 1250)
        self.assertAlmostEqual(qps * 1250 * 8, float(link))
        self.assertAlmostEqual(egress_bits_per_sec(qps, 1250), float(link))

    def test_max_qps_exact(self):
        self.assertAlmostEqual(max_qps_for_bandwidth(8000, 1000), 1.0)

    def test_validation(self):
        with self.assertRaises(ValueError):
            egress_bits_per_sec(-1, 100)
        with self.assertRaises(ValueError):
            egress_bits_per_sec(1, -1)
        with self.assertRaises(ValueError):
            max_qps_for_bandwidth(0, 100)
        with self.assertRaises(ValueError):
            max_qps_for_bandwidth(1000, 0)


class TestFsyncIOPS(unittest.TestCase):
    def test_writes_per_sec(self):
        self.assertAlmostEqual(writes_per_sec_for_fsyncs(100), 100.0)
        self.assertAlmostEqual(writes_per_sec_for_fsyncs(100, 4), 25.0)

    def test_iops_needed(self):
        self.assertAlmostEqual(iops_needed(25), 25.0)
        self.assertAlmostEqual(iops_needed(25, 3.0), 75.0)
        self.assertAlmostEqual(iops_needed(0, 5), 0.0)

    def test_group_commit_story(self):
        # Batching 10 writes per fsync gives 10x writes on same device.
        self.assertAlmostEqual(
            writes_per_sec_for_fsyncs(200, 1.0), 10 * writes_per_sec_for_fsyncs(200, 10.0)
        )

    def test_validation(self):
        with self.assertRaises(ValueError):
            writes_per_sec_for_fsyncs(0)
        with self.assertRaises(ValueError):
            writes_per_sec_for_fsyncs(100, 0)
        with self.assertRaises(ValueError):
            iops_needed(-1)
        with self.assertRaises(ValueError):
            iops_needed(10, 0)


class TestFmtBytes(unittest.TestCase):
    def test_bytes_below_1024(self):
        self.assertEqual(fmt_bytes(0), "0 B")
        self.assertEqual(fmt_bytes(500), "500 B")
        self.assertEqual(fmt_bytes(1023), "1023 B")
        self.assertEqual(fmt_bytes(1), "1 B")

    def test_kib(self):
        self.assertEqual(fmt_bytes(1024), "1 KiB")
        self.assertEqual(fmt_bytes(1536), "1.5 KiB")
        self.assertEqual(fmt_bytes(2048), "2 KiB")

    def test_larger_units(self):
        self.assertEqual(fmt_bytes(1024 * 1024), "1 MiB")
        self.assertEqual(fmt_bytes(1024 * 1024 * 1024), "1 GiB")
        self.assertEqual(fmt_bytes(1024**4), "1 TiB")
        self.assertEqual(fmt_bytes(3 * 1024**3), "3 GiB")
        self.assertEqual(fmt_bytes(int(2.5 * 1024 * 1024)), "2.5 MiB")

    def test_float_input(self):
        self.assertEqual(fmt_bytes(1024.0), "1 KiB")
        self.assertEqual(fmt_bytes(500.0), "500 B")

    def test_negative_raises(self):
        with self.assertRaises(ValueError):
            fmt_bytes(-1)


class TestCapacityReport(unittest.TestCase):
    def test_keys_and_consistency(self):
        report = capacity_report(
            users=86400,
            requests_per_user_per_day=1,
            peak_factor=3.0,
            response_bytes=1000,
            mean_latency_sec=0.1,
            record_bytes=100,
            records_per_day=1000,
            retention_days=30,
            replicas=3,
        )
        self.assertEqual(
            set(report),
            {
                "avg_qps", "peak_qps", "required_concurrency_at_peak",
                "egress_bits_per_sec_at_peak", "storage_bytes", "storage_human",
            },
        )
        self.assertAlmostEqual(report["avg_qps"], 1.0)
        self.assertAlmostEqual(report["peak_qps"], 3.0)
        self.assertAlmostEqual(report["required_concurrency_at_peak"], 0.3)
        self.assertAlmostEqual(
            report["egress_bits_per_sec_at_peak"], 3.0 * 1000 * 8
        )
        self.assertEqual(report["storage_bytes"], 100 * 1000 * 30 * 3)
        self.assertEqual(report["storage_human"], fmt_bytes(report["storage_bytes"]))
        self.assertIsInstance(report["storage_bytes"], int)

    def test_default_replicas(self):
        report = capacity_report(1000, 10, 2.0, 500, 0.05, 200, 100, 7)
        self.assertEqual(report["storage_bytes"], 200 * 100 * 7)
        self.assertAlmostEqual(
            report["peak_qps"], avg_qps(1000, 10) * 2.0
        )

    def test_scenario_scaling(self):
        # Doubling users doubles peak QPS, concurrency, and egress.
        a = capacity_report(10000, 5, 4.0, 2000, 0.2, 300, 100, 10)
        b = capacity_report(20000, 5, 4.0, 2000, 0.2, 300, 100, 10)
        self.assertAlmostEqual(b["peak_qps"], 2 * a["peak_qps"])
        self.assertAlmostEqual(
            b["required_concurrency_at_peak"],
            2 * a["required_concurrency_at_peak"],
        )
        self.assertAlmostEqual(
            b["egress_bits_per_sec_at_peak"], 2 * a["egress_bits_per_sec_at_peak"]
        )

    def test_validation_propagates(self):
        with self.assertRaises(ValueError):
            capacity_report(0, 1, 1.0, 100, 0.1, 10, 10, 1)
        with self.assertRaises(ValueError):
            capacity_report(100, 1, 0.5, 100, 0.1, 10, 10, 1)
        with self.assertRaises(ValueError):
            capacity_report(100, 1, 1.0, 100, 0.1, 10, 10, 1, replicas=0)


if __name__ == "__main__":
    unittest.main()
