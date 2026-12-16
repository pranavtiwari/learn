from __future__ import annotations

import unittest

from agent_eval import (
    BudgetExhaustedError,
    FileDiff,
    FindingKind,
    ModelTier,
    TaskPhase,
    TaskRouteRequest,
    TrialResult,
    audit_agent_diff,
    compare_runs,
    evaluate_trials,
    pass_at_k,
    pass_power_k,
    percentile,
    route_task,
)


class TestMultiTrialBenchmarkHarness(unittest.TestCase):
    def test_pass_at_k_and_pass_power_k_combinatorics(self) -> None:
        # 5 trials, 3 passes, k=2:
        # pass@2 = 1 - C(2, 2)/C(5, 2) = 1 - 1/10 = 0.9
        # pass^2 = C(3, 2)/C(5, 2) = 3/10 = 0.3
        self.assertAlmostEqual(pass_at_k(5, 1, 1), 0.2)
        self.assertAlmostEqual(pass_at_k(5, 3, 2), 0.9)
        self.assertAlmostEqual(pass_power_k(5, 3, 2), 0.3)
        self.assertEqual(pass_at_k(5, 4, 2), 1.0)
        self.assertEqual(pass_power_k(5, 1, 2), 0.0)

        with self.assertRaises(ValueError):
            pass_at_k(3, 4, 1)
        with self.assertRaises(ValueError):
            pass_power_k(3, 2, 4)

    def test_evaluate_trials_and_regression_gate(self) -> None:
        base_trials = [
            TrialResult("t1", 0, True, 1000, 0.01, 100.0),
            TrialResult("t1", 1, True, 1100, 0.01, 120.0),
            TrialResult("t2", 0, True, 1200, 0.01, 200.0),
            TrialResult("t2", 1, False, 1500, 0.02, 300.0),
        ]
        baseline = evaluate_trials("v1", base_trials, k=2)
        self.assertAlmostEqual(baseline.mean_pass_at_1, 0.75)
        self.assertAlmostEqual(baseline.mean_pass_at_k, 1.0)
        self.assertAlmostEqual(baseline.mean_pass_power_k, 0.5)
        self.assertAlmostEqual(baseline.p50_latency_ms, 160.0)
        self.assertAlmostEqual(percentile([10.0, 20.0, 30.0, 40.0], 50.0), 25.0)

        # Regressed candidate: t1 becomes flaky (1/2) and t2 fails both trials (0/2), plus cost spikes.
        cand_trials = [
            TrialResult("t1", 0, True, 2000, 0.05, 500.0),
            TrialResult("t1", 1, False, 2000, 0.05, 600.0),
            TrialResult("t2", 0, False, 2000, 0.05, 700.0),
            TrialResult("t2", 1, False, 2000, 0.05, 800.0),
        ]
        candidate = evaluate_trials("v2", cand_trials, k=2)
        delta = compare_runs(baseline, candidate)
        self.assertFalse(delta.passed)
        self.assertIn("regression:pass@1", delta.violations)
        self.assertIn("regression:pass@k", delta.violations)
        self.assertIn("regression:pass^k", delta.violations)
        self.assertIn("regression:cost", delta.violations)
        self.assertIn("regression:p95_latency", delta.violations)


class TestDiffScopedCodeReviewAuditor(unittest.TestCase):
    def test_detects_weakened_tests_hallucinations_secrets_and_scope(self) -> None:
        sym_table = {"auth.tokens": {"verify_jwt", "TokenError"}}
        diffs = [
            FileDiff(
                path="tests/test_auth.py",
                removed_lines=("        self.assertEqual(user.role, 'admin')",),
                added_lines=("        @unittest.skip('flaky')",),
            ),
            FileDiff(
                path="src/auth/handler.py",
                added_lines=(
                    "from auth.tokens import verify_jwt, parse_magic_claims",
                    'api_key = "sk-liveSecretKeyValue999999"',
                ),
            ),
            FileDiff(
                path="infra/terraform.tf",
                added_lines=("# accidental unrelated edit",),
            ),
        ]
        rep = audit_agent_diff(
            diffs,
            allowed_paths={"tests/test_auth.py", "src/auth"},
            symbol_table=sym_table,
        )
        self.assertFalse(rep.passed)
        kinds = {f.kind for f in rep.findings}
        self.assertEqual(
            kinds,
            {
                FindingKind.WEAKENED_TEST,
                FindingKind.HALLUCINATED_SYMBOL,
                FindingKind.HARDCODED_SECRET,
                FindingKind.OUT_OF_SCOPE_FILE,
            },
        )

    def test_clean_diff_and_justified_test_refactor_pass(self) -> None:
        sym_table = {"auth.tokens": {"verify_jwt"}}
        diffs = [
            FileDiff(
                path="src/auth/handler.py",
                added_lines=(
                    "from auth.tokens import verify_jwt",
                    "token = os.environ['AUTH_TOKEN']",
                ),
            ),
            FileDiff(
                path="tests/test_auth.py",
                removed_lines=("        self.assertTrue(old_helper())",),
                added_lines=(),
                justification="Removed obsolete test for deleted legacy helper",
            ),
        ]
        rep = audit_agent_diff(
            diffs,
            allowed_paths={"src/auth", "tests/test_auth.py"},
            symbol_table=sym_table,
        )
        self.assertTrue(rep.passed)
        self.assertEqual(rep.high_count, 0)


class TestModelRouter(unittest.TestCase):
    def test_planner_vs_executor_routing_escalation_and_budget_cap(self) -> None:
        plan = route_task(
            TaskRouteRequest("arch", TaskPhase.PLANNING, complexity=8, estimated_tokens=2000, remaining_budget_usd=1.0)
        )
        self.assertEqual(plan.selected_tier, ModelTier.FRONTIER)
        self.assertFalse(plan.escalated)

        exec_light = route_task(
            TaskRouteRequest("lint", TaskPhase.EXECUTION, complexity=2, estimated_tokens=2000, remaining_budget_usd=1.0)
        )
        self.assertEqual(exec_light.selected_tier, ModelTier.LIGHT)

        escalated = route_task(
            TaskRouteRequest(
                "lint-retry",
                TaskPhase.EXECUTION,
                complexity=2,
                estimated_tokens=2000,
                remaining_budget_usd=1.0,
                prior_failures=1,
            )
        )
        self.assertEqual(escalated.selected_tier, ModelTier.STANDARD)
        self.assertTrue(escalated.escalated)

        # Escalation wants STANDARD ($0.006 for 2k tokens), but budget only allows LIGHT ($0.001) which still covers complexity=2.
        capped = route_task(
            TaskRouteRequest(
                "lint-capped",
                TaskPhase.EXECUTION,
                complexity=2,
                estimated_tokens=2000,
                remaining_budget_usd=0.002,
                prior_failures=1,
            )
        )
        self.assertEqual(capped.selected_tier, ModelTier.LIGHT)
        self.assertFalse(capped.escalated)

        # Complex architectural task cannot downgrade to LIGHT; insufficient budget raises.
        with self.assertRaises(BudgetExhaustedError):
            route_task(
                TaskRouteRequest(
                    "hard-arch",
                    TaskPhase.PLANNING,
                    complexity=9,
                    estimated_tokens=10000,
                    remaining_budget_usd=0.01,
                )
            )


if __name__ == "__main__":
    unittest.main()
