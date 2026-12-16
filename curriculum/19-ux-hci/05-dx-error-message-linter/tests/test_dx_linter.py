from __future__ import annotations

import unittest

from dx_linter import (
    GOLD_CORPUS,
    DiagnosticKind,
    ErrorDiagnostic,
    OperationSpec,
    evaluate_corpus,
    lint_catalog,
    lint_diagnostic,
    lint_interface,
    rewrite_diagnostic,
    suggest_rewrite,
)


class TestDiagnosticLinter(unittest.TestCase):
    def test_gold_corpus_classification(self) -> None:
        metrics = evaluate_corpus(GOLD_CORPUS)
        self.assertEqual(metrics.total, len(GOLD_CORPUS))
        self.assertEqual(metrics.false_positives, 0)
        self.assertEqual(metrics.false_negatives, 0)
        self.assertEqual(metrics.accuracy, 1.0)
        self.assertEqual(metrics.precision, 1.0)
        self.assertEqual(metrics.recall, 1.0)

    def test_structured_fields_and_locator_rules(self) -> None:
        good = ErrorDiagnostic(
            code="E_BAD_FLAG",
            kind=DiagnosticKind.CLI,
            message="invalid flag",
            what_failed="Could not parse timeout option",
            why="'abc' is not an integer",
            how_to_fix="Pass an integer like --timeout 30",
            field_locator="--timeout",
            exit_code=2,
            category="invalid_input",
        )
        rep = lint_diagnostic(good)
        self.assertTrue(rep.passed)
        self.assertEqual(rep.score, 100)

        missing_loc = ErrorDiagnostic(
            code="E_NO_LOC",
            kind=DiagnosticKind.HTTP_API,
            message="Validation failed because value is negative. Provide a positive integer.",
            http_status=400,
            category="invalid_input",
        )
        rep2 = lint_diagnostic(missing_loc)
        self.assertFalse(rep2.passed)
        self.assertIn("missing-field-locator", rep2.violations)

    def test_anti_patterns_and_status_semantics(self) -> None:
        bare = ErrorDiagnostic(
            code="E1",
            kind=DiagnosticKind.CLI,
            message="ERR_TIMEOUT",
            exit_code=0,
            category="unavailable",
        )
        rep_bare = lint_diagnostic(bare)
        self.assertIn("bare-error-code", rep_bare.violations)
        self.assertIn("zero-exit-on-error", rep_bare.violations)
        self.assertFalse(rep_bare.passed)

        trace = ErrorDiagnostic(
            code="E2",
            kind=DiagnosticKind.HTTP_API,
            message='Traceback (most recent call last):\n  File "app.py", line 9\nValueError: invalid',
            http_status=200,
            category="internal_error",
        )
        rep_trace = lint_diagnostic(trace)
        self.assertIn("raw-stack-trace", rep_trace.violations)
        self.assertIn("missing-how-to-fix", rep_trace.violations)
        self.assertIn("misleading-http-status", rep_trace.violations)

    def test_rewrites_produce_passing_diagnostics(self) -> None:
        for diag, _ in GOLD_CORPUS:
            fixed = rewrite_diagnostic(diag)
            rep = lint_diagnostic(fixed)
            self.assertTrue(rep.passed, f"Rewrite failed for {diag.code}: {rep.violations}")
            self.assertEqual(rep.score, 100)
            suggestion = suggest_rewrite(diag)
            self.assertIn(diag.code, suggestion)


class TestLeastAstonishmentInterface(unittest.TestCase):
    def test_clean_interface_passes(self) -> None:
        ops = [
            OperationSpec(
                name="list_users",
                kind=DiagnosticKind.CLI,
                method="READ",
                idempotent=True,
                has_side_effects=False,
                params=("page_size", "sort_order"),
            ),
            OperationSpec(
                name="delete_user",
                kind=DiagnosticKind.CLI,
                method="DELETE",
                idempotent=True,
                has_side_effects=True,
                params=("user_id", "dry_run"),
            ),
        ]
        rep = lint_interface(ops)
        self.assertTrue(rep.passed)
        self.assertEqual(rep.score, 100)

    def test_flags_naming_side_effects_idempotency_and_defaults(self) -> None:
        ops = [
            OperationSpec(
                name="get_user",
                kind=DiagnosticKind.HTTP_API,
                method="GET",
                idempotent=False,
                has_side_effects=True,
                params=("user_id",),
            ),
            OperationSpec(
                name="deleteUser",
                kind=DiagnosticKind.HTTP_API,
                method="DELETE",
                idempotent=False,
                has_side_effects=True,
                params=("forceDelete",),
                unsafe_defaults=("forceDelete=True",),
            ),
        ]
        rep = lint_interface(ops)
        self.assertFalse(rep.passed)
        self.assertIn("inconsistent-operation-naming", rep.violations)
        self.assertIn("inconsistent-param-naming", rep.violations)
        self.assertIn("side-effect-in-read:get_user", rep.violations)
        self.assertIn("non-idempotent-semantics:get_user", rep.violations)
        self.assertIn("non-idempotent-semantics:deleteUser", rep.violations)
        self.assertIn("surprising-default:deleteUser:forceDelete=True", rep.violations)

    def test_catalog_combines_diagnostics_and_interface(self) -> None:
        good_diag = GOLD_CORPUS[0][0]
        good_op = OperationSpec("create_item", DiagnosticKind.CLI, method="CREATE", idempotent=False)
        cat = lint_catalog([good_diag], [good_op])
        self.assertTrue(cat.passed)
        self.assertEqual(cat.average_score, 100.0)


if __name__ == "__main__":
    unittest.main()
