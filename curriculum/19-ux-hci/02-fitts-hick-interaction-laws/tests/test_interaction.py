from __future__ import annotations

import math
import random
import unittest

from interaction import (
    ChoiceOption,
    Rect,
    Target,
    analyze_interface,
    analyze_menu,
    analyze_targets,
    fitts_index_of_difficulty,
    hick_time_ms,
    predicted_move_time_ms,
)


def tgt(id_: str, x: float, y: float, w: float, h: float, label: str | None = "OK", visible: bool = True) -> Target:
    return Target(id=id_, rect=Rect(x, y, w, h), label=label, visible=visible)


class TestFitts(unittest.TestCase):
    def test_exact_ids(self) -> None:
        self.assertEqual(fitts_index_of_difficulty(0, 50), 0.0)
        self.assertAlmostEqual(fitts_index_of_difficulty(50, 50), 1.0)
        self.assertAlmostEqual(fitts_index_of_difficulty(150, 50), 2.0)
        self.assertAlmostEqual(fitts_index_of_difficulty(350, 50), 3.0)

    def test_move_time_formula(self) -> None:
        self.assertAlmostEqual(predicted_move_time_ms(150, 50), 200 + 150 * 2)
        self.assertAlmostEqual(predicted_move_time_ms(0, 10, a_ms=100, b_ms=50), 100.0)

    def test_invalid_inputs(self) -> None:
        for args in [(-1, 10), (10, 0), (10, -5), (math.inf, 10), (10, math.nan)]:
            with self.assertRaises(ValueError):
                fitts_index_of_difficulty(*args)
        with self.assertRaises(ValueError):
            predicted_move_time_ms(10, 10, a_ms=-1)
        with self.assertRaises(ValueError):
            predicted_move_time_ms(10, 10, b_ms=-1)

    def test_rect_and_target_validation(self) -> None:
        with self.assertRaises(ValueError):
            Rect(-1, 0, 10, 10)
        with self.assertRaises(ValueError):
            Rect(0, 0, math.inf, 10)
        self.assertEqual(Rect(10, 20, 30, 40).center, (25.0, 40.0))
        with self.assertRaises(ValueError):
            Target(id="t", rect=Rect(0, 0, 0, 10), label="x")
        with self.assertRaises(ValueError):
            Target(id=" ", rect=Rect(0, 0, 10, 10), label="x")

    def test_seeded_monotonic_in_distance_inverse_in_width(self) -> None:
        rng = random.Random(42)
        for _ in range(100):
            w = rng.uniform(5, 200)
            d1, d2 = sorted(rng.uniform(0, 1000) for _ in range(2))
            self.assertLessEqual(
                fitts_index_of_difficulty(d1, w), fitts_index_of_difficulty(d2, w)
            )
            self.assertGreaterEqual(
                fitts_index_of_difficulty(d1, w), fitts_index_of_difficulty(d1, w * 2)
            )


class TestHick(unittest.TestCase):
    def test_exact_powers_of_two_minus_one(self) -> None:
        self.assertEqual(hick_time_ms(1), 150.0)
        self.assertEqual(hick_time_ms(3), 300.0)
        self.assertEqual(hick_time_ms(7), 450.0)
        self.assertEqual(hick_time_ms(15), 600.0)
        self.assertEqual(hick_time_ms(3, per_bit_ms=100), 200.0)

    def test_invalid_n(self) -> None:
        for bad in (0, -3):
            with self.assertRaises(ValueError):
                hick_time_ms(bad)
        with self.assertRaises(ValueError):
            hick_time_ms(True)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            hick_time_ms(3, per_bit_ms=-10)


class TestTargets(unittest.TestCase):
    def test_distance_and_effective_width(self) -> None:
        [r] = analyze_targets([tgt("a", 90, 0, 40, 20)], start=(0, 0))
        # centre (110,10); effective width = min(40,20)=20
        self.assertAlmostEqual(r.distance_px, math.hypot(110, 10))
        self.assertEqual(r.effective_width_px, 20.0)
        self.assertEqual(r.violations, ("too-small",))
        self.assertIn("too-small", r.violations)

    def test_size_boundary_24_passes_23_fails(self) -> None:
        [ok] = analyze_targets([tgt("ok", 0, 0, 24, 24)])
        self.assertNotIn("too-small", ok.violations)
        [bad] = analyze_targets([tgt("bad", 0, 0, 23.9, 40)])
        self.assertIn("too-small", bad.violations)

    def test_unlabeled_and_hidden(self) -> None:
        reps = analyze_targets(
            [
                tgt("nolabel", 0, 0, 40, 40, label=None),
                tgt("blank", 0, 0, 40, 40, label="  "),
                tgt("ghost", 0, 0, 40, 40, label=None, visible=False),
                tgt("fine", 0, 0, 40, 40),
            ]
        )
        self.assertEqual(reps[0].violations, ("unlabeled-target",))
        self.assertEqual(reps[1].violations, ("unlabeled-target",))
        self.assertIn("hidden-target", reps[2].violations)
        self.assertNotIn("unlabeled-target", reps[2].violations)
        self.assertEqual(reps[3].violations, ())


class TestMenus(unittest.TestCase):
    def test_hidden_excluded_from_hick_with_disclosure(self) -> None:
        opts = [ChoiceOption(f"o{i}") for i in range(3)] + [
            ChoiceOption(f"h{i}", visible=False) for i in range(10)
        ]
        r = analyze_menu("file", opts, disclosure_available=True)
        self.assertEqual(r.visible_choices, 3)
        self.assertEqual(r.hidden_choices, 10)
        self.assertEqual(r.hick_ms, 300.0)
        self.assertEqual(r.violations, ())

    def test_hidden_without_disclosure_is_recall_violation(self) -> None:
        opts = [ChoiceOption("a"), ChoiceOption("b", visible=False)]
        r = analyze_menu("m", opts)
        self.assertIn("hidden-options-without-disclosure", r.violations)

    def test_recall_heavy_unlabeled_and_icon_controls(self) -> None:
        opts = [
            ChoiceOption(None),
            ChoiceOption("", icon_only=True),
            ChoiceOption("Save", icon_only=True),
        ]
        r = analyze_menu("toolbar", opts)
        self.assertIn("unlabeled-choice", r.violations)
        # both unlabeled visible options flagged; icon one also gets icon violation
        self.assertEqual(r.violations.count("unlabeled-choice"), 2)
        self.assertIn("icon-only-without-label", r.violations)

    def test_working_memory_boundaries(self) -> None:
        def menu(n: int) -> object:
            return analyze_menu("m", [ChoiceOption(f"o{i}") for i in range(n)])

        self.assertEqual(menu(7).warnings, ())  # type: ignore[attr-defined]
        self.assertEqual(menu(7).violations, ())  # type: ignore[attr-defined]
        r8 = menu(8)
        self.assertEqual(r8.warnings, ("working-memory-load",))  # type: ignore[attr-defined]
        self.assertEqual(r8.violations, ())  # type: ignore[attr-defined]
        r9 = menu(9)
        self.assertEqual(r9.violations, ())  # type: ignore[attr-defined]
        r10 = menu(10)
        self.assertIn("exceeds-working-memory", r10.violations)  # type: ignore[attr-defined]

    def test_no_visible_choices(self) -> None:
        r = analyze_menu("empty", [ChoiceOption("x", visible=False)], disclosure_available=True)
        self.assertEqual(r.hick_ms, 0.0)
        self.assertIn("no-visible-choices", r.violations)
        r2 = analyze_menu("bare", [])
        self.assertIn("no-visible-choices", r2.violations)


class TestInterface(unittest.TestCase):
    def test_aggregation_prefixes_and_slowest(self) -> None:
        rep = analyze_interface(
            [tgt("near", 0, 0, 48, 48), tgt("far", 500, 0, 48, 48, label=None)],
            [("main", [ChoiceOption("A")])],
        )
        self.assertEqual(rep.slowest_target_id, "far")
        self.assertIn("target:far:unlabeled-target", rep.violations)
        self.assertFalse(rep.passed)

    def test_clean_interface_passes_and_empty_slowest_none(self) -> None:
        rep = analyze_interface([tgt("a", 0, 0, 48, 48)], [("m", [ChoiceOption("OK")])])
        self.assertTrue(rep.passed)
        self.assertEqual(rep.violations, ())
        empty = analyze_interface([], [])
        self.assertIsNone(empty.slowest_target_id)
        self.assertTrue(empty.passed)


if __name__ == "__main__":
    unittest.main()
