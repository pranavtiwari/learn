"""Lesson 08-08 tests: PII redaction, k-anonymity/l-diversity, epsilon-DP."""

from __future__ import annotations

import copy
import math
import random
import statistics
import unittest

from privacy import (
    BudgetExhaustedError,
    DPQueryEngine,
    KResult,
    PrivacyAccountant,
    Redactor,
    check_k_anonymity,
    check_l_diversity,
    find_pii,
    laplace_sample,
    luhn_valid,
    redact_text,
    suppress_to_k,
)


def _records() -> list[dict]:
    # Groups over (zip, age): sizes 3, 2, 1.
    return [
        {"zip": "10001", "age": 30, "dx": "flu"},
        {"zip": "10001", "age": 30, "dx": "cold"},
        {"zip": "10001", "age": 30, "dx": "flu"},
        {"zip": "10002", "age": 40, "dx": "flu"},
        {"zip": "10002", "age": 40, "dx": "flu"},
        {"zip": "10003", "age": 50, "dx": "cold"},
    ]


class TestLuhn(unittest.TestCase):
    def test_valid_cards(self):
        self.assertTrue(luhn_valid("4111111111111111"))
        self.assertTrue(luhn_valid("378282246310005"))  # Amex, 15 digits
        self.assertTrue(luhn_valid("4111 1111 1111 1111"))
        self.assertTrue(luhn_valid("4111-1111-1111-1111"))

    def test_invalid_cards(self):
        self.assertFalse(luhn_valid("4111111111111112"))
        self.assertFalse(luhn_valid("123"))
        self.assertFalse(luhn_valid(""))
        self.assertFalse(luhn_valid("4111a11111111111"))
        self.assertFalse(luhn_valid("411111111111"))  # 12 digits: too short


class TestFindPII(unittest.TestCase):
    def test_crafted_sentence_exact_kinds_values_spans(self):
        text = (
            "Contact alice@example.com, ssn 123-45-6789, "
            "card 4111 1111 1111 1111, call (555) 123-4567 now."
        )
        findings = find_pii(text)
        self.assertEqual(
            [f.kind for f in findings],
            ["email", "ssn", "credit_card", "phone"],
        )
        for f in findings:
            self.assertEqual(text[f.start : f.end], f.value)
            self.assertEqual(f.start, text.index(f.value))
        self.assertEqual(findings[0].value, "alice@example.com")
        self.assertEqual(findings[1].value, "123-45-6789")
        self.assertEqual(findings[2].value, "4111 1111 1111 1111")
        self.assertEqual(findings[3].value, "(555) 123-4567")

    def test_phone_variants(self):
        for raw in (
            "+1-555-123-4567",
            "555-123-4567",
            "(555) 123-4567",
            "5551234567",
        ):
            findings = find_pii(f"call {raw}!")
            self.assertEqual(
                [(f.kind, f.value) for f in findings], [("phone", raw)], raw
            )

    def test_invalid_credit_card_not_found(self):
        self.assertEqual(find_pii("card 4111111111111112 declined"), [])
        self.assertEqual(find_pii("no pii here at all"), [])

    def test_dashed_card_or_id_does_not_match_phone(self):
        for text in (
            "id 4111-555-123-4568",
            "ref 555-123-4567-99",
            "code 123-456-7890-1234",
            "order 99-555-123-4567-01",
        ):
            with self.subTest(text=text):
                self.assertEqual(find_pii(text), [])

    def test_dashed_credit_card_span_has_no_trailing_space(self):
        text = "card 4111-1111-1111-1111 end"
        findings = find_pii(text)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].kind, "credit_card")
        self.assertEqual(findings[0].value, "4111-1111-1111-1111")
        self.assertEqual(text[findings[0].start : findings[0].end], findings[0].value)

    def test_adjacent_phone_and_card_both_found_non_overlapping(self):
        text = "5551234567 4111111111111111"
        findings = find_pii(text)
        self.assertEqual([f.kind for f in findings], ["phone", "credit_card"])
        spans = [(f.start, f.end) for f in findings]
        self.assertLessEqual(spans[0][1], spans[1][0])


class TestRedactor(unittest.TestCase):
    def test_replace_exact_string(self):
        text = "mail alice@example.com or call 555-123-4567"
        self.assertEqual(
            redact_text(text), "mail [REDACTED] or call [REDACTED]"
        )
        self.assertEqual(
            Redactor(replacement="***").redact_text(text),
            "mail *** or call ***",
        )

    def test_tokenize_consistency_and_fresh_reset(self):
        r = Redactor()
        out = r.redact_text(
            "alice@example.com alice@example.com 555-123-4567 555-987-6543",
            mode="tokenize",
        )
        self.assertEqual(out, "[email_1] [email_1] [phone_1] [phone_2]")
        # Same instance: same value keeps its token across calls.
        self.assertEqual(
            r.redact_text("again alice@example.com", mode="tokenize"),
            "again [email_1]",
        )
        # Fresh instance / module-level helper resets counters.
        self.assertEqual(
            Redactor().redact_text("alice@example.com", mode="tokenize"),
            "[email_1]",
        )
        self.assertEqual(
            redact_text("a@b.com a@b.com", mode="tokenize"),
            "[email_1] [email_1]",
        )

    def test_invalid_mode_raises(self):
        with self.assertRaises(ValueError):
            Redactor().redact_text("alice@example.com", mode="bogus")
        with self.assertRaises(ValueError):
            redact_text("alice@example.com", mode="bogus")

    def test_redact_obj_nested_keys_and_no_mutation(self):
        obj = {
            "alice@example.com": {
                "phones": ["555-123-4567", ("555-123-4567",)],
                "tags": {"555-123-4567"},
                "count": 3,
                "ok": True,
                "nothing": None,
            },
            42: "bob@test.org",
        }
        original = copy.deepcopy(obj)
        out = Redactor().redact_obj(obj)
        self.assertEqual(obj, original)  # input untouched
        self.assertEqual(
            out,
            {
                "[email_1]": {
                    "phones": ["[phone_1]", ("[phone_1]",)],
                    "tags": {"[phone_1]"},
                    "count": 3,
                    "ok": True,
                    "nothing": None,
                },
                42: "[email_2]",
            },
        )
        self.assertIsInstance(out["[email_1]"]["phones"], list)
        self.assertIsInstance(out["[email_1]"]["phones"][1], tuple)
        self.assertIsInstance(out["[email_1]"]["tags"], set)


class TestKAnonymity(unittest.TestCase):
    def test_groups_min_and_violating(self):
        result = check_k_anonymity(_records(), ["zip", "age"], 2)
        self.assertEqual(result, KResult(False, 1, (("10003", 50),)))
        ok = check_k_anonymity(_records(), ["zip", "age"], 1)
        self.assertTrue(ok.is_k_anonymous)
        self.assertEqual(ok.min_group_size, 1)
        self.assertEqual(ok.violating_groups, ())

    def test_empty_records_vacuously_anonymous(self):
        self.assertEqual(
            check_k_anonymity([], ["zip"], 2), KResult(True, 0, ())
        )

    def test_missing_key_groups_as_none(self):
        recs = [{"zip": "1"}, {"other": 1}]
        result = check_k_anonymity(recs, ["zip"], 2)
        self.assertFalse(result.is_k_anonymous)
        self.assertEqual(result.min_group_size, 1)

    def test_invalid_k_raises(self):
        with self.assertRaises(ValueError):
            check_k_anonymity(_records(), ["zip"], 0)

    def test_suppress_to_k_passes_check_and_preserves_order_identity(self):
        recs = _records()
        kept = suppress_to_k(recs, ["zip", "age"], 2)
        self.assertEqual(kept, recs[:5])
        self.assertIs(kept[0], recs[0])
        result = check_k_anonymity(kept, ["zip", "age"], 2)
        self.assertTrue(result.is_k_anonymous)
        self.assertEqual(result.min_group_size, 2)

    def test_l_diversity(self):
        recs = _records()
        # (10001,30) has {flu, cold} -> ok at l=2; others have 1 distinct.
        self.assertEqual(
            check_l_diversity(recs, ["zip", "age"], "dx", 2),
            [("10002", 40), ("10003", 50)],
        )
        self.assertEqual(
            check_l_diversity(recs, ["zip", "age"], "dx", 1), []
        )
        with self.assertRaises(ValueError):
            check_l_diversity(recs, ["zip"], "dx", 0)


class TestAccountantAndLaplace(unittest.TestCase):
    def test_accountant_spend_remaining_and_exhaustion(self):
        acc = PrivacyAccountant(1.0)
        self.assertEqual(acc.spent, 0.0)
        self.assertEqual(acc.remaining, 1.0)
        acc.spend(0.4)
        self.assertAlmostEqual(acc.spent, 0.4)
        self.assertAlmostEqual(acc.remaining, 0.6)
        with self.assertRaises(BudgetExhaustedError):
            acc.spend(0.7)
        self.assertAlmostEqual(acc.spent, 0.4)  # failed spend not recorded
        acc.spend(0.6)  # exactly reaching the budget is allowed
        self.assertAlmostEqual(acc.remaining, 0.0)

    def test_accountant_validation(self):
        for bad in (0, -1.0, float("nan"), float("inf"), float("-inf")):
            with self.subTest(bad_total=bad):
                with self.assertRaises(ValueError):
                    PrivacyAccountant(bad)
        acc = PrivacyAccountant(1.0)
        for bad in (0, -0.5, float("nan"), float("inf"), float("-inf")):
            with self.subTest(bad_spend=bad):
                with self.assertRaises(ValueError):
                    acc.spend(bad)
        self.assertEqual(acc.spent, 0.0)

    def test_accountant_relative_rounding_and_tiny_budget(self):
        # Tiny budget must not be bypassed by flat 1e-12 slack.
        tiny = PrivacyAccountant(1e-13)
        with self.assertRaises(BudgetExhaustedError):
            tiny.spend(2e-13)
        self.assertEqual(tiny.spent, 0.0)

        # Float addition rounding (0.1 + 0.2 + 0.7 > 1.0 by ~2.2e-16) succeeds,
        # and once exhausted no further tiny spend is permitted.
        acc = PrivacyAccountant(1.0)
        acc.spend(0.1)
        acc.spend(0.2)
        acc.spend(0.7)
        self.assertEqual(acc.remaining, 0.0)
        with self.assertRaises(BudgetExhaustedError):
            acc.spend(1e-13)

    def test_laplace_first_sample_matches_inverse_cdf(self):
        probe = random.Random(0)
        u = probe.random() - 0.5
        if u == 0:
            expected = 0.0
        else:
            sign = 1.0 if u > 0 else -1.0
            expected = -2.0 * sign * math.log(1.0 - 2.0 * abs(u))
        self.assertAlmostEqual(laplace_sample(2.0, random.Random(0)), expected)

    def test_laplace_scale_validation(self):
        for bad in (0, -1.0, float("nan"), float("inf"), float("-inf")):
            with self.subTest(scale=bad):
                with self.assertRaises(ValueError):
                    laplace_sample(bad, random.Random(0))

    def test_laplace_empirical_mean_and_scale_effect(self):
        rng = random.Random(3)
        draws = [laplace_sample(1.0, rng) for _ in range(2000)]
        self.assertLess(abs(statistics.mean(draws)), 0.1)

        rng1 = random.Random(42)
        sd1 = statistics.pstdev(
            [laplace_sample(1.0, rng1) for _ in range(4000)]
        )
        rng2 = random.Random(43)
        sd2 = statistics.pstdev(
            [laplace_sample(2.0, rng2) for _ in range(4000)]
        )
        # Laplace sd = scale*sqrt(2), so doubling scale doubles sd (~2x).
        self.assertAlmostEqual(sd2 / sd1, 2.0, delta=0.4)


class TestDPQueryEngine(unittest.TestCase):
    def _engine(self, seed: int = 0, budget: float = 2.0) -> DPQueryEngine:
        recs = [{"x": 10.0}, {"x": 20.0}, {"x": 30.0}]
        return DPQueryEngine(recs, budget, seed=seed)

    def test_seeded_reproducibility(self):
        a, b = self._engine(), self._engine()
        self.assertEqual(a.count(0.5), b.count(0.5))
        self.assertEqual(
            a.sum_query("x", 0, 100, 0.5), b.sum_query("x", 0, 100, 0.5)
        )
        self.assertEqual(
            a.histogram("x", [0, 15, 40], 0.5),
            b.histogram("x", [0, 15, 40], 0.5),
        )

    def test_count_and_sum_spend_budget(self):
        e = self._engine()
        noisy_count = e.count(0.5)
        self.assertIsInstance(noisy_count, float)
        self.assertAlmostEqual(e.accountant.spent, 0.5)
        e.sum_query("x", 0, 30, 0.5)  # true sum 60, small-ish noise
        self.assertAlmostEqual(e.accountant.spent, 1.0)
        self.assertAlmostEqual(e.accountant.remaining, 1.0)

    def test_mean_query_close_with_large_n(self):
        recs = [{"x": 50.0} for _ in range(1000)]
        e = DPQueryEngine(recs, 1.0, seed=1)
        # sensitivity (100-0)/1000 = 0.1, scale 0.1 at eps=1: tight noise.
        self.assertAlmostEqual(e.mean_query("x", 0, 100, 1.0), 50.0, delta=1.0)

    def test_histogram_spends_once_and_length(self):
        e = self._engine()
        out = e.histogram("x", [0, 15, 25, 30], 0.5)
        self.assertEqual(len(out), 3)
        self.assertAlmostEqual(e.accountant.spent, 0.5)  # once, not per bin
        # Last bin is inclusive of its upper edge: x=30 lands in bin 2.
        # With tiny noise (eps large relative to scale) counts are approx.
        e2 = DPQueryEngine([{"x": 30.0}], 10.0, seed=5)
        hist = e2.histogram("x", [0, 15, 30], 10.0)
        self.assertGreater(hist[1], hist[0] + 0.5)

    def test_budget_exhaustion_across_queries(self):
        e = self._engine(budget=1.0)
        e.count(0.6)
        with self.assertRaises(BudgetExhaustedError):
            e.count(0.5)
        self.assertAlmostEqual(e.accountant.spent, 0.6)
        # A query that fits exactly still succeeds.
        e.count(0.4)
        self.assertAlmostEqual(e.accountant.spent, 1.0)

    def test_validation_errors_and_state_preservation(self):
        e = self._engine(seed=7, budget=1.0)
        e.count(0.4)
        spent_before = e.accountant.spent
        rng_state_before = e.rng.getstate()

        bad_calls = [
            (ValueError, lambda: e.sum_query("x", 100, 0, 0.5)),
            (ValueError, lambda: e.mean_query("x", 10, 10, 0.5)),
            (ValueError, lambda: e.sum_query("x", float("nan"), 10, 0.5)),
            (ValueError, lambda: e.sum_query("x", 0, float("inf"), 0.5)),
            (ValueError, lambda: e.mean_query("x", 0, 10, float("nan"))),
            (KeyError, lambda: e.sum_query("missing", 0, 100, 0.5)),
            (KeyError, lambda: e.mean_query("missing", 0, 100, 0.5)),
            (KeyError, lambda: e.histogram("missing", [0, 10], 0.5)),
            (ValueError, lambda: e.histogram("x", [0], 0.5)),
            (ValueError, lambda: e.histogram("x", [0, 30, 15], 0.5)),
            (ValueError, lambda: e.histogram("x", [0, float("nan"), 10], 0.5)),
            (ValueError, lambda: e.histogram("x", [0, float("inf")], 0.5)),
            (ValueError, lambda: e.count(0)),
            (ValueError, lambda: e.count(float("nan"))),
            (ValueError, lambda: e.count(float("inf"))),
            (BudgetExhaustedError, lambda: e.count(0.7)),
            (BudgetExhaustedError, lambda: e.sum_query("x", 0, 10, 0.7)),
            (BudgetExhaustedError, lambda: e.mean_query("x", 0, 10, 0.7)),
            (BudgetExhaustedError, lambda: e.histogram("x", [0, 10], 0.7)),
        ]
        for exc_cls, fn in bad_calls:
            with self.assertRaises(exc_cls):
                fn()
            self.assertEqual(e.accountant.spent, spent_before)
            self.assertEqual(e.rng.getstate(), rng_state_before)

        # Non-finite record values rejected before spending or drawing RNG.
        bad_recs = DPQueryEngine([{"x": float("nan")}], 1.0, seed=1)
        rng0 = bad_recs.rng.getstate()
        with self.assertRaises(ValueError):
            bad_recs.sum_query("x", 0, 10, 0.5)
        with self.assertRaises(ValueError):
            bad_recs.mean_query("x", 0, 10, 0.5)
        with self.assertRaises(ValueError):
            bad_recs.histogram("x", [0, 10], 0.5)
        self.assertEqual(bad_recs.accountant.spent, 0.0)
        self.assertEqual(bad_recs.rng.getstate(), rng0)

        empty = DPQueryEngine([], 1.0, seed=0)
        with self.assertRaises(ValueError):
            empty.mean_query("x", 0, 100, 0.5)

    def test_outlier_clamping_and_nonzero_lower_bound(self):
        raw = [{"x": -50.0}, {"x": 105.0}, {"x": 500.0}]
        clamped = [{"x": 100.0}, {"x": 105.0}, {"x": 110.0}]
        e_raw = DPQueryEngine(raw, 5.0, seed=11)
        e_clamped = DPQueryEngine(clamped, 5.0, seed=11)
        self.assertEqual(
            e_raw.sum_query("x", 100.0, 110.0, 1.0),
            e_clamped.sum_query("x", 100.0, 110.0, 1.0),
        )
        self.assertEqual(
            e_raw.mean_query("x", 100.0, 110.0, 1.0),
            e_clamped.mean_query("x", 100.0, 110.0, 1.0),
        )

    def test_bounded_histogram_uses_l1_sensitivity_2(self):
        recs = [{"x": 2.0}, {"x": 8.0}]
        eps = 0.5
        seed = 19
        hist = DPQueryEngine(recs, 2.0, seed=seed).histogram("x", [0.0, 5.0, 10.0], eps)
        rng = random.Random(seed)
        expected = [
            1 + laplace_sample(2.0 / eps, rng),
            1 + laplace_sample(2.0 / eps, rng),
        ]
        self.assertEqual(hist, expected)

    def test_empirical_epsilon_dp_density_ratio_neighboring_datasets(self):
        eps = 1.0
        trials = 15_000

        # 1. Bounded histogram (replace-one neighbor moves 1 record between bins):
        #    S = {y0 >= 1, y1 <= 0}. Under exact 2/eps scale, ratio == exp(eps).
        #    (Under buggy 1/eps scale, ratio would be exp(2*eps) ~= 7.39.)
        e_d = DPQueryEngine([{"x": 1.0}], trials * eps, seed=101)
        e_dp = DPQueryEngine([{"x": 9.0}], trials * eps, seed=102)
        hits_d = 0
        hits_dp = 0
        for _ in range(trials):
            y0, y1 = e_d.histogram("x", [0.0, 5.0, 10.0], eps)
            if y0 >= 1.0 and y1 <= 0.0:
                hits_d += 1
            z0, z1 = e_dp.histogram("x", [0.0, 5.0, 10.0], eps)
            if z0 >= 1.0 and z1 <= 0.0:
                hits_dp += 1
        ratio_hist = hits_d / hits_dp
        self.assertLessEqual(ratio_hist, math.exp(eps) * 1.25)
        self.assertGreaterEqual(ratio_hist, math.exp(-eps) * 0.75)

        # 2. Sum query with out-of-bounds outliers clamped to [0, 10]:
        s_d = DPQueryEngine([{"x": 1000.0}], trials * eps, seed=201)
        s_dp = DPQueryEngine([{"x": -500.0}], trials * eps, seed=202)
        sum_hits_d = sum(1 for _ in range(trials) if s_d.sum_query("x", 0.0, 10.0, eps) >= 10.0)
        sum_hits_dp = sum(1 for _ in range(trials) if s_dp.sum_query("x", 0.0, 10.0, eps) >= 10.0)
        ratio_sum = sum_hits_d / sum_hits_dp
        self.assertLessEqual(ratio_sum, math.exp(eps) * 1.25)
        self.assertGreaterEqual(ratio_sum, math.exp(-eps) * 0.75)


if __name__ == "__main__":
    unittest.main()
