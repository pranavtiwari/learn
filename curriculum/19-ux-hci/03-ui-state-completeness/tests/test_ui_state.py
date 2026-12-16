from __future__ import annotations

import math
import unittest

from ui_state import (
    REQUIRED_STATES,
    ActionKind,
    ActionSpec,
    ConfirmationPolicy,
    DoubleSubmitError,
    ScreenController,
    ScreenSpec,
    ScreenState,
    StateSpec,
    audit_screen_states,
    audit_screen_suite,
    recommend_confirmation,
)


def _complete_states() -> tuple[StateSpec, ...]:
    return (
        StateSpec(ScreenState.EMPTY, offers_recovery=True),
        StateSpec(ScreenState.LOADING, deterministic_progress=True),
        StateSpec(ScreenState.PARTIAL, offers_recovery=True),
        StateSpec(ScreenState.ERROR, preserves_input=True, offers_recovery=True),
        StateSpec(ScreenState.POPULATED),
    )


class TestStateMachineTransitions(unittest.TestCase):
    def test_initial_empty_vs_populated(self) -> None:
        empty_ctrl = ScreenController()
        snap = empty_ctrl.snapshot()
        self.assertEqual(snap.state, ScreenState.EMPTY)
        self.assertEqual(snap.items, ())
        self.assertTrue(bool(snap.status_message))

        pop_ctrl = ScreenController(["item-1", "item-2"])
        self.assertEqual(pop_ctrl.snapshot().state, ScreenState.POPULATED)
        self.assertEqual(pop_ctrl.snapshot().items, ("item-1", "item-2"))

    def test_loading_partial_populated_and_empty_cycle(self) -> None:
        ctrl = ScreenController()
        s1 = ctrl.begin_load(progress=0.1, status="Fetching page 1")
        self.assertEqual(s1.state, ScreenState.LOADING)
        self.assertEqual(s1.progress, 0.1)
        self.assertEqual(s1.in_flight_action, "__load__")

        s2 = ctrl.update_progress(0.5, partial_items=["a", "b"])
        self.assertEqual(s2.state, ScreenState.PARTIAL)
        self.assertEqual(s2.items, ("a", "b"))
        self.assertEqual(s2.progress, 0.5)

        s3 = ctrl.complete_load(["a", "b", "c"])
        self.assertEqual(s3.state, ScreenState.POPULATED)
        self.assertIsNone(s3.in_flight_action)
        self.assertIsNone(s3.progress)

        ctrl.begin_load()
        s4 = ctrl.complete_load([])
        self.assertEqual(s4.state, ScreenState.EMPTY)

    def test_double_submit_guard_blocks_concurrent_actions(self) -> None:
        ctrl = ScreenController(["a"])
        ctrl.begin_submit("save-item")
        with self.assertRaises(DoubleSubmitError):
            ctrl.begin_submit("save-item")
        with self.assertRaises(DoubleSubmitError):
            ctrl.begin_load()

        ctrl.complete_submit(["a", "b"])
        snap = ctrl.snapshot()
        self.assertIsNone(snap.in_flight_action)
        # Subsequent submit is allowed once in-flight clears.
        ctrl.begin_submit("archive-item")
        self.assertEqual(ctrl.snapshot().in_flight_action, "archive-item")

    def test_preserves_draft_input_on_error_and_recovers(self) -> None:
        ctrl = ScreenController(["existing"])
        ctrl.set_draft("title", "Quarterly report")
        ctrl.set_draft("owner", "alice")
        ctrl.begin_submit("create-report")

        err_snap = ctrl.fail("503 Service Unavailable")
        self.assertEqual(err_snap.state, ScreenState.ERROR)
        self.assertEqual(err_snap.error_message, "503 Service Unavailable")
        self.assertEqual(
            err_snap.draft_input, {"title": "Quarterly report", "owner": "alice"}
        )
        self.assertEqual(err_snap.items, ("existing",))
        self.assertIsNone(err_snap.in_flight_action)

        # External mutation of snapshot draft_input must not mutate controller state.
        err_snap.draft_input["title"] = "tampered"
        self.assertEqual(ctrl.snapshot().draft_input["title"], "Quarterly report")

        # Retry succeeds and clears draft.
        ctrl.begin_submit("create-report")
        ok_snap = ctrl.complete_submit(["existing", "Quarterly report"])
        self.assertEqual(ok_snap.state, ScreenState.POPULATED)
        self.assertEqual(ok_snap.draft_input, {})

    def test_reversible_undo_vs_irreversible_modal_gate(self) -> None:
        self.assertEqual(
            recommend_confirmation(ActionKind.REVERSIBLE),
            ConfirmationPolicy.UNDO_TOAST,
        )
        self.assertEqual(
            recommend_confirmation(ActionKind.IRREVERSIBLE),
            ConfirmationPolicy.MODAL_CONFIRM,
        )

        ctrl = ScreenController(["row-1", "row-2"])
        # Reversible action executes immediately and supports undo.
        s1 = ctrl.begin_submit("archive-row", kind=ActionKind.REVERSIBLE)
        self.assertFalse(s1.confirmation_required)
        self.assertEqual(s1.in_flight_action, "archive-row")
        s2 = ctrl.complete_submit(["row-1"])
        self.assertTrue(s2.undo_available)

        s_undo = ctrl.undo()
        self.assertEqual(s_undo.items, ("row-1", "row-2"))
        self.assertEqual(s_undo.state, ScreenState.POPULATED)
        self.assertFalse(s_undo.undo_available)

        # Irreversible action requires explicit confirmation before going in flight.
        gate = ctrl.begin_submit(
            "purge-workspace", kind=ActionKind.IRREVERSIBLE, confirmed=False
        )
        self.assertTrue(gate.confirmation_required)
        self.assertIsNone(gate.in_flight_action)

        go = ctrl.begin_submit(
            "purge-workspace", kind=ActionKind.IRREVERSIBLE, confirmed=True
        )
        self.assertFalse(go.confirmation_required)
        self.assertEqual(go.in_flight_action, "purge-workspace")
        done = ctrl.complete_submit([])
        self.assertEqual(done.state, ScreenState.EMPTY)
        self.assertFalse(done.undo_available)

    def test_invalid_transitions_and_progress_validation(self) -> None:
        ctrl = ScreenController()
        with self.assertRaises(ValueError):
            ctrl.begin_load(progress=1.5)
        with self.assertRaises(ValueError):
            ctrl.begin_load(progress=math.nan)
        with self.assertRaises(ValueError):
            ctrl.update_progress(0.5)
        with self.assertRaises(ValueError):
            ctrl.complete_load([])
        with self.assertRaises(ValueError):
            ctrl.complete_submit([])
        with self.assertRaises(ValueError):
            ctrl.fail("boom")
        with self.assertRaises(ValueError):
            ctrl.undo()

        ctrl.begin_load(progress=0.4)
        with self.assertRaises(ValueError):
            ctrl.update_progress(0.2)  # regression


class TestCompletenessAuditor(unittest.TestCase):
    def test_complete_screen_passes(self) -> None:
        spec = ScreenSpec(
            name="invoices",
            states=_complete_states(),
            actions=(
                ActionSpec("archive", ActionKind.REVERSIBLE, True, ConfirmationPolicy.UNDO_TOAST),
                ActionSpec("delete-forever", ActionKind.IRREVERSIBLE, True, ConfirmationPolicy.MODAL_CONFIRM),
            ),
        )
        rep = audit_screen_states(spec)
        self.assertTrue(rep.passed)
        self.assertEqual(rep.score, 100)
        self.assertEqual(rep.missing_states, ())
        self.assertEqual(rep.covered_states, REQUIRED_STATES)

    def test_flags_missing_states_and_anti_patterns(self) -> None:
        spec = ScreenSpec(
            name="broken-checkout",
            states=(
                StateSpec(ScreenState.EMPTY, offers_recovery=False),
                StateSpec(ScreenState.LOADING, deterministic_progress=False, shows_status=False),
                StateSpec(ScreenState.ERROR, preserves_input=False, offers_recovery=False),
            ),
            actions=(
                ActionSpec("pay-now", ActionKind.IRREVERSIBLE, disables_while_in_flight=False, confirmation=ConfirmationPolicy.NONE),
                ActionSpec("remove-coupon", ActionKind.REVERSIBLE, disables_while_in_flight=True, confirmation=ConfirmationPolicy.MODAL_CONFIRM),
            ),
        )
        rep = audit_screen_states(spec)
        self.assertFalse(rep.passed)
        self.assertEqual(rep.missing_states, (ScreenState.PARTIAL, ScreenState.POPULATED))
        for expected in (
            "missing-state:partial",
            "missing-state:populated",
            "missing-empty-action",
            "nondeterministic-progress:loading",
            "hidden-status:loading",
            "lost-input-on-error",
            "missing-error-recovery",
            "missing-double-submit-guard:pay-now",
            "missing-irreversible-confirm:pay-now",
            "unnecessary-modal-confirm:remove-coupon",
        ):
            self.assertIn(expected, rep.violations)
        self.assertEqual(rep.score, 0)

    def test_suite_audit(self) -> None:
        good = ScreenSpec(name="ok", states=_complete_states())
        bad = ScreenSpec(name="missing-all", states=())
        suite = audit_screen_suite([good, bad])
        self.assertFalse(suite.passed)
        self.assertEqual(suite.failing_names, ("missing-all",))
        self.assertTrue(audit_screen_suite([]).passed)


if __name__ == "__main__":
    unittest.main()
