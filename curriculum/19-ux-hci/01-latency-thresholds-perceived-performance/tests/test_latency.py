from __future__ import annotations

import math
import random
import unittest

from latency import (
    Band,
    Screen,
    audit_screens,
    check_budget,
    classify_latency,
    evaluate_screen,
    feedback_deadline_ms,
    feedback_time_ms,
    perceived_latency_ms,
    recommend_for_latency,
    recommend_technique,
    required_feedback,
)


class TestBands(unittest.TestCase):
    def test_boundaries_belong_to_faster_band(self) -> None:
        self.assertEqual(classify_latency(0), Band.INSTANT)
        self.assertEqual(classify_latency(100), Band.INSTANT)
        self.assertEqual(classify_latency(100.01), Band.FLOW)
        self.assertEqual(classify_latency(1000), Band.FLOW)
        self.assertEqual(classify_latency(1000.01), Band.ATTENTION)
        self.assertEqual(classify_latency(10000), Band.ATTENTION)
        self.assertEqual(classify_latency(10000.01), Band.EXCEEDED)
        self.assertEqual(classify_latency(10**9), Band.EXCEEDED)

    def test_invalid_latency_raises(self) -> None:
        for bad in (-1, -0.001, math.inf, -math.inf, math.nan):
            with self.assertRaises(ValueError):
                classify_latency(bad)

    def test_required_feedback_per_band(self) -> None:
        self.assertEqual(required_feedback(Band.INSTANT), "none")
        self.assertEqual(required_feedback(Band.FLOW), "immediate-acknowledgement")
        self.assertEqual(required_feedback(Band.ATTENTION), "progress-indicator")
        self.assertEqual(required_feedback(Band.EXCEEDED), "progress-indicator-with-deadline")
        self.assertEqual(required_feedback(50), "none")
        self.assertEqual(required_feedback(5000), "progress-indicator")

    def test_feedback_deadlines(self) -> None:
        self.assertEqual(feedback_deadline_ms(Band.FLOW), 100.0)
        self.assertEqual(feedback_deadline_ms(Band.ATTENTION), 1000.0)
        self.assertEqual(feedback_deadline_ms(20000), 1000.0)

    def test_screen_validation(self) -> None:
        with self.assertRaises(ValueError):
            Screen(name=" ", actual_ms=10)
        with self.assertRaises(ValueError):
            Screen(name="x", actual_ms=-5)
        with self.assertRaises(ValueError):
            Screen(name="x", actual_ms=10, prefetch_lead_ms=-1)
        with self.assertRaises(ValueError):
            Screen(name="x", actual_ms=math.nan)


class TestPerceived(unittest.TestCase):
    def test_prefetch_subtracts_lead_floored_at_zero(self) -> None:
        s = Screen(name="a", actual_ms=2000, prefetched=True, prefetch_lead_ms=700)
        self.assertEqual(perceived_latency_ms(s), 1300.0)
        s2 = Screen(name="b", actual_ms=300, prefetched=True, prefetch_lead_ms=9999)
        self.assertEqual(perceived_latency_ms(s2), 0.0)
        s3 = Screen(name="c", actual_ms=2000, prefetched=False, prefetch_lead_ms=700)
        self.assertEqual(perceived_latency_ms(s3), 2000.0)

    def test_safe_optimistic_caps_at_100_unsafe_does_not(self) -> None:
        safe = Screen(name="s", actual_ms=5000, optimistic=True, optimistic_safe=True)
        self.assertEqual(perceived_latency_ms(safe), 100.0)
        unsafe = Screen(name="u", actual_ms=5000, optimistic=True, optimistic_safe=False)
        self.assertEqual(perceived_latency_ms(unsafe), 5000.0)
        not_shown = Screen(name="n", actual_ms=5000, optimistic=False, optimistic_safe=True)
        self.assertEqual(perceived_latency_ms(not_shown), 5000.0)

    def test_feedback_time_sources(self) -> None:
        self.assertEqual(feedback_time_ms(Screen(name="a", actual_ms=500, skeleton=True)), 0.0)
        self.assertEqual(feedback_time_ms(Screen(name="b", actual_ms=500, progress=True)), 0.0)
        self.assertEqual(
            feedback_time_ms(Screen(name="c", actual_ms=500, first_feedback_ms=42)), 42.0
        )
        self.assertTrue(math.isinf(feedback_time_ms(Screen(name="d", actual_ms=500))))


class TestEvaluate(unittest.TestCase):
    def test_blank_slow_screen_flags_missing_feedback(self) -> None:
        r = evaluate_screen(Screen(name="blank", actual_ms=2500))
        self.assertEqual(r.band, Band.ATTENTION)
        self.assertIn("missing-feedback", r.violations)
        self.assertIn("exceeds-budget", r.violations)  # FLOW budget 1000
        self.assertFalse(r.passed)
        self.assertEqual(r.score, 100 - 30 * len(r.violations))

    def test_skeleton_satisfies_feedback_but_not_budget(self) -> None:
        r = evaluate_screen(Screen(name="sk", actual_ms=2500, skeleton=True))
        self.assertNotIn("missing-feedback", r.violations)
        self.assertNotIn("late-feedback", r.violations)
        self.assertIn("exceeds-budget", r.violations)

    def test_late_feedback_flagged(self) -> None:
        r = evaluate_screen(Screen(name="late", actual_ms=800, first_feedback_ms=500))
        self.assertIn("late-feedback", r.violations)
        r2 = evaluate_screen(Screen(name="ok", actual_ms=800, first_feedback_ms=50))
        self.assertNotIn("late-feedback", r2.violations)
        self.assertTrue(r2.passed)

    def test_instant_needs_no_feedback(self) -> None:
        r = evaluate_screen(Screen(name="fast", actual_ms=80, target_band=Band.INSTANT))
        self.assertTrue(r.passed)
        self.assertEqual(r.required_feedback, "none")
        self.assertEqual(r.recommended_technique, "none")

    def test_unsafe_optimistic_violation(self) -> None:
        r = evaluate_screen(Screen(name="u", actual_ms=300, optimistic=True, optimistic_safe=False))
        self.assertIn("unsafe-optimistic", r.violations)

    def test_exceeded_flagged(self) -> None:
        r = evaluate_screen(Screen(name="slow", actual_ms=30000, progress=True))
        self.assertIn("exceeds-attention-limit", r.violations)
        self.assertEqual(r.band, Band.EXCEEDED)

    def test_safe_optimistic_passes_flow_budget(self) -> None:
        r = evaluate_screen(
            Screen(name="opt", actual_ms=6000, optimistic=True, optimistic_safe=True)
        )
        self.assertEqual(r.perceived_ms, 100.0)
        self.assertEqual(r.perceived_band, Band.INSTANT)
        self.assertTrue(r.passed)


class TestRecommendAndBudget(unittest.TestCase):
    def test_recommend_for_latency_tree(self) -> None:
        self.assertEqual(recommend_for_latency(50), "none")
        self.assertEqual(recommend_for_latency(500), "skeleton")
        self.assertEqual(recommend_for_latency(500, optimistic_possible=True), "optimistic")
        self.assertEqual(recommend_for_latency(4000), "progress")
        self.assertEqual(recommend_for_latency(4000, prefetch_lead_ms=3500), "prefetch")
        self.assertEqual(recommend_for_latency(4000, prefetch_lead_ms=100), "progress")

    def test_screen_recommendation_prefers_safe_optimistic(self) -> None:
        s = Screen(name="x", actual_ms=3000, optimistic_safe=True)
        self.assertEqual(recommend_technique(s), "optimistic")
        # unsafe optimistic capability must not be recommended
        s2 = Screen(name="y", actual_ms=3000, optimistic_safe=False)
        self.assertNotEqual(recommend_technique(s2), "optimistic")
        # passing screen -> none
        s3 = Screen(name="z", actual_ms=3000, optimistic_safe=True, optimistic=True)
        self.assertEqual(recommend_technique(s3), "none")

    def test_check_budget(self) -> None:
        self.assertTrue(check_budget(Screen(name="a", actual_ms=500, first_feedback_ms=10)))
        self.assertFalse(check_budget(Screen(name="b", actual_ms=500)))  # no feedback
        self.assertFalse(check_budget(Screen(name="c", actual_ms=5000, progress=True)))  # FLOW budget
        self.assertTrue(
            check_budget(
                Screen(name="d", actual_ms=5000, progress=True, target_band=Band.ATTENTION)
            )
        )
        with self.assertRaises(ValueError):
            check_budget(Screen(name="e", actual_ms=10), budget_ms=0)

    def test_audit_preserves_order_and_failing(self) -> None:
        rep = audit_screens(
            [
                Screen(name="good", actual_ms=50),
                Screen(name="bad", actual_ms=9000),
                Screen(name="good2", actual_ms=200, skeleton=True),
            ]
        )
        self.assertEqual([r.name for r in rep.reports], ["good", "bad", "good2"])
        self.assertEqual(rep.failing_names, ("bad",))
        self.assertFalse(rep.passed)
        self.assertTrue(audit_screens([]).passed)

    def test_seeded_random_band_monotonic(self) -> None:
        rng = random.Random(19)
        vals = sorted(rng.uniform(0, 20000) for _ in range(200))
        bands = [classify_latency(v) for v in vals]
        order = {Band.INSTANT: 0, Band.FLOW: 1, Band.ATTENTION: 2, Band.EXCEEDED: 3}
        self.assertEqual([order[b] for b in bands], sorted(order[b] for b in bands))


if __name__ == "__main__":
    unittest.main()
