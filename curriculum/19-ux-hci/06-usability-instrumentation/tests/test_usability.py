from __future__ import annotations

import random
import unittest

from usability import (
    EventType,
    InteractionEvent,
    StruggleType,
    compare_variants,
    compute_funnel,
    compute_task_times,
    detect_struggles,
    evaluate_experiment,
    required_sample_size,
)


class TestFunnelAndTaskTimes(unittest.TestCase):
    def test_ordered_funnel_prevents_skip_ahead_and_computes_drop_off(self) -> None:
        events = [
            # Session s1 completes all 3 steps (arriving out of order in stream)
            InteractionEvent("s1", 300, EventType.STEP, step_name="confirm"),
            InteractionEvent("s1", 100, EventType.STEP, step_name="cart"),
            InteractionEvent("s1", 200, EventType.STEP, step_name="shipping"),
            # Session s2 drops after shipping
            InteractionEvent("s2", 100, EventType.STEP, step_name="cart"),
            InteractionEvent("s2", 250, EventType.STEP, step_name="shipping"),
            # Session s3 drops after cart
            InteractionEvent("s3", 100, EventType.STEP, step_name="cart"),
            # Session s4 skips cart and hits confirm directly (must not count)
            InteractionEvent("s4", 100, EventType.STEP, step_name="confirm"),
        ]
        rep = compute_funnel(events, ["cart", "shipping", "confirm"])
        self.assertEqual(rep.total_sessions, 3)
        self.assertEqual(rep.completed_sessions, 1)
        self.assertAlmostEqual(rep.overall_conversion, 1 / 3, places=6)
        self.assertEqual([s.entered for s in rep.steps], [3, 2, 1])
        self.assertEqual([s.dropped_off for s in rep.steps], [0, 1, 1])
        self.assertAlmostEqual(rep.steps[1].drop_off_rate, 1 / 3, places=6)
        self.assertAlmostEqual(rep.steps[2].drop_off_rate, 0.5, places=6)

    def test_task_completion_median_p95_and_empty_case(self) -> None:
        empty = compute_task_times([])
        self.assertIsNone(empty.median_ms)
        self.assertIsNone(empty.p95_ms)
        self.assertEqual(empty.completion_rate, 0.0)

        events: list[InteractionEvent] = []
        # 20 completions: 100, 200, ..., 2000 ms + 5 abandons
        for i in range(1, 21):
            sid = f"c-{i}"
            events.append(InteractionEvent(sid, 1000, EventType.TASK_START))
            events.append(InteractionEvent(sid, 1000 + i * 100, EventType.TASK_COMPLETE))
        for i in range(5):
            sid = f"a-{i}"
            events.append(InteractionEvent(sid, 1000, EventType.TASK_START))
            events.append(InteractionEvent(sid, 2500, EventType.TASK_ABANDON))

        stats = compute_task_times(events)
        self.assertEqual(stats.completed_count, 20)
        self.assertEqual(stats.abandoned_count, 5)
        self.assertAlmostEqual(stats.completion_rate, 0.8, places=6)
        self.assertAlmostEqual(stats.median_ms or 0.0, 1050.0, places=4)
        self.assertAlmostEqual(stats.p95_ms or 0.0, 1905.0, places=4)


class TestStruggleDetection(unittest.TestCase):
    def test_seeded_telemetry_high_recall_and_low_false_positives(self) -> None:
        rng = random.Random(1906)
        events: list[InteractionEvent] = []

        # 40 clean sessions: spaced clicks on different interactive buttons + 1 normal peek
        for i in range(40):
            sid = f"clean-{i}"
            t = 100.0
            for b in ("btn-a", "btn-b", "btn-c"):
                events.append(InteractionEvent(sid, t, EventType.CLICK, target_id=b, interactive=True))
                t += rng.uniform(700.0, 1200.0)
            # Normal single-item inspection: list -> detail -> list (only 1 cycle, not pogo-sticking)
            events.append(InteractionEvent(sid, t, EventType.NAVIGATE, screen="/list"))
            events.append(InteractionEvent(sid, t + 1000, EventType.NAVIGATE, screen="/detail"))
            events.append(InteractionEvent(sid, t + 2500, EventType.NAVIGATE, screen="/list"))

        # Injected ground-truth struggle sessions
        # 1) Rage click: 4 rapid clicks on submit button within 500ms
        for k in range(4):
            events.append(
                InteractionEvent("rage-1", 500 + k * 140, EventType.CLICK, target_id="submit-btn")
            )
        # 2) Dead-element click: non-interactive banner
        events.append(
            InteractionEvent("dead-1", 800, EventType.CLICK, target_id="hero-img", interactive=False)
        )
        # 3) Backtracking pogo-sticking: /search -> /item1 -> /search -> /item2 -> /search
        for idx, scr in enumerate(("/search", "/item1", "/search", "/item2", "/search")):
            events.append(InteractionEvent("back-1", 1000 + idx * 1200, EventType.NAVIGATE, screen=scr))

        rng.shuffle(events)
        signals = detect_struggles(events)

        clean_signals = [s for s in signals if s.session_id.startswith("clean-")]
        self.assertEqual(clean_signals, [])

        by_session = {(s.session_id, s.kind, s.target_id): s.count for s in signals}
        self.assertEqual(by_session.get(("rage-1", StruggleType.RAGE_CLICK, "submit-btn")), 4)
        self.assertEqual(by_session.get(("dead-1", StruggleType.DEAD_CLICK, "hero-img")), 1)
        self.assertEqual(by_session.get(("back-1", StruggleType.BACKTRACKING, "/search")), 2)


class TestStatisticalComparison(unittest.TestCase):
    def test_welch_t_test_and_power_detection(self) -> None:
        rng = random.Random(42)
        control = [rng.gauss(5000.0, 400.0) for _ in range(60)]
        treatment = [rng.gauss(4300.0, 350.0) for _ in range(60)]
        rep = compare_variants(control, treatment)
        self.assertTrue(rep.significant)
        self.assertLess(rep.p_value, 0.001)
        self.assertLess(rep.ci_high, 0.0)
        self.assertFalse(rep.underpowered)
        self.assertGreater(rep.observed_power, 0.99)

        # Tiny underpowered sample with noisy data
        tiny_rep = compare_variants([5000.0, 5600.0, 4400.0], [4900.0, 5500.0, 4300.0])
        self.assertFalse(tiny_rep.significant)
        self.assertTrue(tiny_rep.underpowered)

    def test_required_sample_size_and_experiment_report(self) -> None:
        n_req = required_sample_size(mde=200.0, std_dev=500.0, alpha=0.05, power=0.80)
        self.assertGreaterEqual(n_req, 95)
        self.assertLessEqual(n_req, 105)

        rng = random.Random(7)
        events: list[InteractionEvent] = []
        for variant, mean_ms in (("control", 3000.0), ("treatment", 2100.0)):
            for i in range(40):
                sid = f"{variant}-{i}"
                events.append(InteractionEvent(sid, 0, EventType.STEP, step_name="start", variant=variant))
                events.append(InteractionEvent(sid, 100, EventType.STEP, step_name="done", variant=variant))
                events.append(InteractionEvent(sid, 100, EventType.TASK_START, variant=variant))
                dur = max(200.0, rng.gauss(mean_ms, 250.0))
                events.append(InteractionEvent(sid, 100 + dur, EventType.TASK_COMPLETE, variant=variant))

        exp = evaluate_experiment(events, ["start", "done"])
        self.assertEqual(exp.control.funnel.overall_conversion, 1.0)
        self.assertTrue(exp.task_time_comparison.significant)
        self.assertLess(exp.task_time_comparison.diff_mean, -500.0)
        self.assertFalse(exp.task_time_comparison.underpowered)


if __name__ == "__main__":
    unittest.main()
