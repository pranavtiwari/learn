import unittest

from alerting import (
    Alert,
    AlertManager,
    BurnWindow,
    Panel,
    burn_rate,
    evaluate_windows,
    red_metrics,
    use_metrics,
    validate_dashboard,
)


def valid_panels():
    return [
        Panel("Service RED", "red", ("request_rate", "error_ratio", "duration_p95")),
        Panel("CPU USE", "use", ("cpu_utilization", "cpu_saturation", "cpu_errors")),
    ]


class TestDashboard(unittest.TestCase):
    def test_valid_dashboard(self):
        self.assertEqual(validate_dashboard(valid_panels()), [])

    def test_missing_signals_and_duplicates(self):
        panels = [Panel("Only RED rate", "red", ("rate",)), Panel("Only RED rate", "red", ("rate",))]
        issues = validate_dashboard(panels)
        self.assertTrue(any("duplicate" in i for i in issues))
        self.assertTrue(any("error" in i for i in issues))
        self.assertTrue(any("utilization" in i for i in issues))
        issues2 = validate_dashboard([Panel("", "weird", ())])
        self.assertTrue(any("empty title" in i for i in issues2))
        self.assertTrue(any("invalid kind" in i for i in issues2))

    def test_red_use_metrics(self):
        red = red_metrics(100, 4, [0.1, 0.2, 0.3])
        self.assertEqual(red.rate, 100.0)
        self.assertAlmostEqual(red.error_ratio, 0.04)
        self.assertAlmostEqual(red.avg_duration, 0.2)
        self.assertEqual(red_metrics(0, 0, []).error_ratio, 0.0)
        with self.assertRaises(ValueError):
            red_metrics(10, 11, [])
        with self.assertRaises(ValueError):
            red_metrics(10, 1, [-0.5])
        use = use_metrics(0.5, 0.2, 3)
        self.assertEqual((use.utilization, use.saturation, use.errors), (0.5, 0.2, 3.0))
        with self.assertRaises(ValueError):
            use_metrics(1.5, 0.2, 0)


class TestBurnRate(unittest.TestCase):
    def test_burn_rate_math(self):
        self.assertAlmostEqual(burn_rate(0.0144, 0.999), 14.4)
        self.assertEqual(burn_rate(0.0, 0.99), 0.0)
        for bad in (lambda: burn_rate(1.5, 0.99), lambda: burn_rate(0.1, 1.0), lambda: burn_rate(0.1, 0.0)):
            with self.assertRaises(ValueError):
                bad()

    def test_multi_window_requires_both(self):
        # 99.9% SLO: budget 0.001. fast-burn needs ratio >= 0.0144 in both windows.
        windows = {
            "fast-burn": {"long": 0.02, "short": 0.02},
            "slow-burn": {"long": 0.02, "short": 0.001},  # short too low
        }
        alerts = evaluate_windows(windows, 0.999, timestamp=42.0)
        self.assertEqual([a.name for a in alerts], ["fast-burn"])
        self.assertEqual(alerts[0].severity, "page")
        self.assertEqual(alerts[0].timestamp, 42.0)
        self.assertAlmostEqual(alerts[0].burn_rate, 20.0)

    def test_ordering_and_custom_rules(self):
        rules = (
            BurnWindow("aaa-ticket", 10, 5, 2.0, "ticket"),
            BurnWindow("zzz-page", 10, 5, 2.0, "page"),
        )
        windows = {"aaa-ticket": {"long": 0.1, "short": 0.1}, "zzz-page": {"long": 0.1, "short": 0.1}}
        alerts = evaluate_windows(windows, 0.99, rules=rules)
        self.assertEqual([a.name for a in alerts], ["zzz-page", "aaa-ticket"])
        self.assertEqual(evaluate_windows({}, 0.99), [])
        with self.assertRaises(ValueError):
            evaluate_windows({"fast-burn": {"long": 0.5}}, 0.999)
        with self.assertRaises(ValueError):
            Alert("x", "critical", 1.0, 0.0)


class TestAlertManager(unittest.TestCase):
    def test_duplicate_suppression(self):
        mgr = AlertManager(group_window_s=300.0, flap_threshold=100, flap_window_s=10000.0)
        alert = Alert("fast-burn", "page", 20.0, 0.0, "fast-burn")
        self.assertIsNotNone(mgr.notify(alert, 0.0))
        self.assertIsNone(mgr.notify(alert, 100.0))
        self.assertIsNotNone(mgr.notify(alert, 300.0))

    def test_page_inhibits_ticket_same_group(self):
        mgr = AlertManager(group_window_s=300.0, flap_threshold=100)
        page = Alert("fast-burn", "page", 20.0, 0.0, "checkout")
        ticket = Alert("slow-burn", "ticket", 7.0, 10.0, "checkout")
        other = Alert("slow-burn", "ticket", 7.0, 10.0, "search")
        self.assertIsNotNone(mgr.notify(page, 0.0))
        self.assertIsNone(mgr.notify(ticket, 10.0))
        self.assertIsNotNone(mgr.notify(other, 10.0))

    def test_flap_suppression_and_recovery(self):
        mgr = AlertManager(group_window_s=0.0, flap_threshold=3, flap_window_s=600.0)
        alert = Alert("flappy", "ticket", 5.0, 0.0, "flappy")
        for t in (0.0, 10.0, 20.0):
            self.assertIsNotNone(mgr.notify(alert, t))
        self.assertIsNone(mgr.notify(alert, 30.0))
        self.assertIsNotNone(mgr.notify(alert, 700.0))

    def test_group_alerts(self):
        mgr = AlertManager()
        a = Alert("b-rule", "ticket", 3.0, 2.0, "g1")
        b = Alert("a-rule", "page", 15.0, 1.0, "g1")
        c = Alert("c-rule", "ticket", 3.0, 0.0, "")
        groups = mgr.group_alerts([a, b, c])
        self.assertEqual(list(groups), ["c-rule", "g1"])
        self.assertEqual([x.name for x in groups["g1"]], ["a-rule", "b-rule"])


if __name__ == "__main__":
    unittest.main()
