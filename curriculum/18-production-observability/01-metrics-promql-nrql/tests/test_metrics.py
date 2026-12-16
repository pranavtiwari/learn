import math
import unittest

from metrics import (
    CardinalityError,
    MetricsRegistry,
    counter_rate,
    histogram_quantile,
    sum_by_label,
)


class TestRegistry(unittest.TestCase):
    def test_counter_and_gauge(self):
        r = MetricsRegistry()
        self.assertEqual(r.inc_counter("http_requests_total", 2, {"method": "GET"}), 2.0)
        self.assertEqual(r.inc_counter("http_requests_total", labels={"method": "GET"}), 3.0)
        self.assertEqual(r.get("http_requests_total", {"method": "GET"}), 3.0)
        self.assertEqual(r.get("missing_total"), 0.0)
        self.assertEqual(r.set_gauge("queue_depth", 7, {"queue": "jobs"}), 7.0)
        self.assertEqual(r.add_gauge("queue_depth", -2, {"queue": "jobs"}), 5.0)
        self.assertEqual(r.series_count(), 2)

    def test_invalid_inputs(self):
        r = MetricsRegistry()
        for fn in (
            lambda: r.inc_counter("bad-name"),
            lambda: r.inc_counter("ok_total", -1),
            lambda: r.inc_counter("ok_total", True),
            lambda: r.inc_counter("ok_total", float("inf")),
            lambda: r.inc_counter("ok_total", 1, {"bad label": "x"}),
            lambda: r.inc_counter("ok_total", 1, {"method": 200}),
            lambda: r.set_gauge("g", float("nan")),
            lambda: MetricsRegistry(max_series=0),
        ):
            with self.assertRaises(ValueError):
                fn()

    def test_cardinality_guard(self):
        r = MetricsRegistry(max_series=2)
        r.inc_counter("a_total", 1, {"i": "1"})
        r.inc_counter("a_total", 1, {"i": "2"})
        r.inc_counter("a_total", 1, {"i": "1"})  # existing series ok
        with self.assertRaises(CardinalityError):
            r.inc_counter("a_total", 1, {"i": "3"})
        with self.assertRaises(ValueError):  # subclass check
            r.set_gauge("new_gauge", 1)

    def test_histogram_and_exposition(self):
        r = MetricsRegistry()
        r.observe_histogram("request_duration_seconds", 0.05, {"route": "/pay"}, buckets=(0.1, 0.5, 1.0))
        snap = r.observe_histogram("request_duration_seconds", 0.4, {"route": "/pay"}, buckets=(0.1, 0.5, 1.0))
        self.assertEqual(snap.counts, (1, 2, 2))
        self.assertEqual(snap.total_count, 2)
        self.assertAlmostEqual(snap.sum, 0.45)
        with self.assertRaises(ValueError):
            r.observe_histogram("request_duration_seconds", 0.2, {"route": "/pay"}, buckets=(0.2, 1.0))
        with self.assertRaises(ValueError):
            r.observe_histogram("request_duration_seconds", -1, {"route": "/pay"})
        text = r.exposition()
        self.assertIn('request_duration_seconds_bucket{le="0.1",route="/pay"} 1\n', text)
        self.assertIn('request_duration_seconds_bucket{le="+Inf",route="/pay"} 2\n', text)
        self.assertIn("request_duration_seconds_count", text)
        self.assertEqual(r.histogram("absent").total_count, 0)


class TestQueries(unittest.TestCase):
    def test_rate_with_reset(self):
        samples = [(0.0, 100.0), (10.0, 160.0), (20.0, 5.0), (30.0, 35.0)]
        # increases: 60 + 5 (reset) + 30 = 95 over 30s
        self.assertAlmostEqual(counter_rate(samples, 0, 30), 95 / 30)
        self.assertAlmostEqual(counter_rate(samples, 10, 30), 35 / 20)
        self.assertEqual(counter_rate(samples, 100, 200), 0.0)
        self.assertEqual(counter_rate([(0.0, 5.0)], 0, 10), 0.0)
        with self.assertRaises(ValueError):
            counter_rate(samples, 30, 0)
        with self.assertRaises(ValueError):
            counter_rate([(0.0, -1.0), (1.0, 0.0)], 0, 1)

    def test_histogram_quantile(self):
        buckets = (0.1, 0.5, 1.0)
        counts = (10, 40, 50)
        self.assertAlmostEqual(histogram_quantile(0.0, buckets, counts), 0.0)
        self.assertAlmostEqual(histogram_quantile(0.5, buckets, counts), 0.1 + 0.4 * 15 / 30)
        self.assertAlmostEqual(histogram_quantile(0.9, buckets, counts), 0.5 + 0.5 * 5 / 10)
        self.assertAlmostEqual(histogram_quantile(1.0, buckets, counts), 1.0)
        self.assertTrue(math.isnan(histogram_quantile(0.5, buckets, (0, 0, 0))))
        for bad in (
            lambda: histogram_quantile(1.5, buckets, counts),
            lambda: histogram_quantile(0.5, buckets, (40, 10, 50)),
            lambda: histogram_quantile(0.5, (0.5, 0.1), (1, 2)),
            lambda: histogram_quantile(0.5, buckets, (1, 2)),
        ):
            with self.assertRaises(ValueError):
                bad()

    def test_sum_by_label(self):
        series = [({"method": "GET"}, 3.0), ({"method": "GET"}, 2.0), ({"method": "POST"}, 4.0), ({}, 1.0)]
        self.assertEqual(sum_by_label(series, "method"), {"GET": 5.0, "POST": 4.0, "": 1.0})
        with self.assertRaises(ValueError):
            sum_by_label(series, "bad label")


if __name__ == "__main__":
    unittest.main()
