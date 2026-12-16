from __future__ import annotations

import unittest

from plan_loop import (
    ActionType,
    PhaseViolationError,
    PlanExecutor,
    PlanSpec,
    PlanStep,
    ScopeDriftError,
    VerificationGateError,
    VerificationResult,
    WorkflowPhase,
)


def _sample_plan(*, multi_cmd: bool = False) -> PlanSpec:
    cmds = (
        ("python3 -m unittest", "python3 -m py_compile src/auth.py")
        if multi_cmd
        else ("python3 -m unittest",)
    )
    return PlanSpec(
        goal="Fix token expiry check in auth.py",
        steps=(
            PlanStep("s1", "Update expiry comparison", ("src/auth.py",)),
            PlanStep("s2", "Add regression test", ("tests/test_auth.py",)),
        ),
        target_files=("src/auth.py", "tests/test_auth.py"),
        verification_commands=cmds,
        replan_if=("Auth schema requires migration", "Repeated test failure"),
    )


class TestPlanPhaseGating(unittest.TestCase):
    def test_plan_phase_is_read_only_until_plan_submitted(self) -> None:
        exe = PlanExecutor()
        self.assertEqual(exe.snapshot().phase, WorkflowPhase.PLAN)

        # Read-only exploration works in PLAN phase.
        exe.perform_exploration(ActionType.READ_FILE, "src/auth.py")
        exe.perform_exploration(ActionType.SEARCH, "expires_at")

        # Mutations are blocked in PLAN phase.
        with self.assertRaises(PhaseViolationError):
            exe.perform_exploration(ActionType.EDIT_FILE, "src/auth.py")
        with self.assertRaises(PhaseViolationError):
            exe.record_edit("src/auth.py")
        with self.assertRaises(PhaseViolationError):
            exe.record_exec_write("rm -rf build")
        with self.assertRaises(PhaseViolationError):
            exe.finish()

        # Submitting a valid plan transitions to EXECUTE.
        snap = exe.submit_plan(_sample_plan())
        self.assertEqual(snap.phase, WorkflowPhase.EXECUTE)

    def test_incomplete_plan_spec_rejected(self) -> None:
        with self.assertRaises(ValueError):
            PlanSpec(
                goal="Missing replan triggers",
                steps=(PlanStep("s1", "Do work", ("a.py",)),),
                target_files=("a.py",),
                verification_commands=("python3 -m unittest",),
                replan_if=(),
            )


class TestVerificationGateAndScopeDrift(unittest.TestCase):
    def test_scope_drift_and_unverified_claim_rejected(self) -> None:
        exe = PlanExecutor()
        exe.submit_plan(_sample_plan())

        with self.assertRaises(ScopeDriftError):
            exe.record_edit("src/billing.py")

        exe.record_edit("./src/auth.py", step_id="s1")
        with self.assertRaises(VerificationGateError):
            exe.finish()

        # Unrelated command cannot satisfy plan verification gate.
        exe.record_verification(VerificationResult("echo ok", passed=True, exit_code=0))
        with self.assertRaises(VerificationGateError):
            exe.finish()

        exe.record_verification(
            VerificationResult("python3 -m unittest", passed=True, exit_code=0)
        )

        # Claiming an unedited file at finish() fails as scope/claim drift.
        with self.assertRaises(ScopeDriftError):
            exe.finish(claimed_files=["src/auth.py", "tests/test_auth.py"])

        done = exe.finish(claimed_files=["src/auth.py"])
        self.assertEqual(done.phase, WorkflowPhase.DONE)
        self.assertEqual(done.unverified_files, ())

    def test_edit_invalidates_prior_verification_and_requires_all_cmds(self) -> None:
        exe = PlanExecutor()
        exe.submit_plan(_sample_plan(multi_cmd=True))
        exe.record_edit("src/auth.py", step_id="s1")

        exe.record_verification(
            VerificationResult("python3 -m unittest", passed=True, exit_code=0)
        )
        # Second verification command has not run yet.
        with self.assertRaises(VerificationGateError):
            exe.finish()

        exe.record_verification(
            VerificationResult("python3 -m py_compile src/auth.py", passed=True, exit_code=0)
        )
        # A subsequent edit invalidates previous passes.
        exe.record_edit("tests/test_auth.py", step_id="s2")
        self.assertEqual(exe.snapshot().unverified_files, ("tests/test_auth.py",))
        with self.assertRaises(VerificationGateError):
            exe.finish()

        exe.record_verification(
            VerificationResult("python3 -m unittest", passed=True, exit_code=0)
        )
        exe.record_verification(
            VerificationResult("python3 -m py_compile src/auth.py", passed=True, exit_code=0)
        )
        done = exe.finish()
        self.assertEqual(done.phase, WorkflowPhase.DONE)
        self.assertEqual(done.completed_steps, ("s1", "s2"))


class TestThrashingAndHandback(unittest.TestCase):
    def test_repeated_failure_signature_triggers_handback_and_replan(self) -> None:
        exe = PlanExecutor(max_fix_attempts=5, repeat_failure_threshold=2)
        exe.submit_plan(_sample_plan())
        exe.record_edit("src/auth.py", step_id="s1")

        s1 = exe.record_verification(
            VerificationResult(
                "python3 -m unittest",
                passed=False,
                exit_code=1,
                failure_signature="AssertionError: expected 401 got 200",
            )
        )
        self.assertEqual(s1.phase, WorkflowPhase.EXECUTE)
        self.assertEqual(s1.fix_attempts, 1)

        s2 = exe.record_verification(
            VerificationResult(
                "python3 -m unittest",
                passed=False,
                exit_code=1,
                failure_signature="AssertionError: expected 401 got 200",
            )
        )
        self.assertEqual(s2.phase, WorkflowPhase.HANDBACK)
        self.assertIsNotNone(s2.handback_report)
        assert s2.handback_report is not None
        self.assertEqual(s2.handback_report.reason, "repeated-failure-signature")
        self.assertEqual(s2.handback_report.unverified_files, ("src/auth.py",))

        # Cannot edit while in HANDBACK until a revised plan is submitted.
        with self.assertRaises(PhaseViolationError):
            exe.record_edit("src/auth.py")

        # Replan resumes EXECUTE while retaining unverified_files.
        resumed = exe.submit_plan(_sample_plan())
        self.assertEqual(resumed.phase, WorkflowPhase.EXECUTE)
        self.assertEqual(resumed.fix_attempts, 0)
        self.assertEqual(resumed.unverified_files, ("src/auth.py",))

        exe.record_verification(
            VerificationResult("python3 -m unittest", passed=True, exit_code=0)
        )
        self.assertEqual(exe.finish().phase, WorkflowPhase.DONE)

    def test_max_fix_attempts_and_manual_enter_plan_mode(self) -> None:
        exe = PlanExecutor(max_fix_attempts=2, repeat_failure_threshold=3)
        exe.submit_plan(_sample_plan())
        exe.record_verification(
            VerificationResult("python3 -m unittest", False, 1, "err-a")
        )
        s2 = exe.record_verification(
            VerificationResult("python3 -m unittest", False, 1, "err-b")
        )
        self.assertEqual(s2.phase, WorkflowPhase.HANDBACK)
        assert s2.handback_report is not None
        self.assertEqual(s2.handback_report.reason, "max-fix-attempts")

        exe2 = PlanExecutor()
        exe2.submit_plan(_sample_plan())
        hb = exe2.enter_plan_mode("Discovered missing DB migration")
        self.assertEqual(hb.phase, WorkflowPhase.HANDBACK)
        assert hb.handback_report is not None
        self.assertEqual(hb.handback_report.reason, "manual-replan")


if __name__ == "__main__":
    unittest.main()
