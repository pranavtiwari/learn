"""Lesson 19-03: complete UI state coverage & screen controller (solution)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum


class ScreenState(str, Enum):
    EMPTY = "empty"
    LOADING = "loading"
    PARTIAL = "partial"
    ERROR = "error"
    POPULATED = "populated"


REQUIRED_STATES: tuple[ScreenState, ...] = (
    ScreenState.EMPTY,
    ScreenState.LOADING,
    ScreenState.PARTIAL,
    ScreenState.ERROR,
    ScreenState.POPULATED,
)


class ActionKind(str, Enum):
    REVERSIBLE = "reversible"
    IRREVERSIBLE = "irreversible"


class ConfirmationPolicy(str, Enum):
    NONE = "none"
    UNDO_TOAST = "undo-toast"
    MODAL_CONFIRM = "modal-confirm"


class DoubleSubmitError(RuntimeError):
    """Raised when an action or load is initiated while another is in flight."""


def _validate_non_empty(value: str, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value


def _validate_progress(value: float) -> float:
    v = float(value)
    if not math.isfinite(v) or v < 0.0 or v > 1.0:
        raise ValueError(f"progress must be finite and in [0.0, 1.0], got {value!r}")
    return v


@dataclass(frozen=True)
class StateSpec:
    state: ScreenState
    renders_ui: bool = True
    shows_status: bool = True
    preserves_input: bool = True
    offers_recovery: bool = True
    deterministic_progress: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.state, ScreenState):
            object.__setattr__(self, "state", ScreenState(self.state))


@dataclass(frozen=True)
class ActionSpec:
    name: str
    kind: ActionKind
    disables_while_in_flight: bool = True
    confirmation: ConfirmationPolicy = ConfirmationPolicy.UNDO_TOAST

    def __post_init__(self) -> None:
        _validate_non_empty(self.name, "action name")
        if not isinstance(self.kind, ActionKind):
            object.__setattr__(self, "kind", ActionKind(self.kind))
        if not isinstance(self.confirmation, ConfirmationPolicy):
            object.__setattr__(self, "confirmation", ConfirmationPolicy(self.confirmation))


@dataclass(frozen=True)
class ScreenSpec:
    name: str
    states: tuple[StateSpec, ...] = ()
    actions: tuple[ActionSpec, ...] = ()

    def __post_init__(self) -> None:
        _validate_non_empty(self.name, "screen name")
        object.__setattr__(self, "states", tuple(self.states))
        object.__setattr__(self, "actions", tuple(self.actions))


@dataclass(frozen=True)
class UndoRecord:
    action_name: str
    previous_items: tuple[str, ...]
    previous_state: ScreenState


@dataclass(frozen=True)
class ScreenSnapshot:
    state: ScreenState
    items: tuple[str, ...]
    draft_input: dict[str, str]
    in_flight_action: str | None
    status_message: str
    progress: float | None
    error_message: str | None
    undo_available: bool
    confirmation_required: bool


@dataclass(frozen=True)
class StateAuditReport:
    name: str
    covered_states: tuple[ScreenState, ...]
    missing_states: tuple[ScreenState, ...]
    violations: tuple[str, ...]
    score: int
    passed: bool


@dataclass(frozen=True)
class AuditSuiteReport:
    reports: tuple[StateAuditReport, ...]
    failing_names: tuple[str, ...]
    passed: bool


def recommend_confirmation(kind: ActionKind) -> ConfirmationPolicy:
    if not isinstance(kind, ActionKind):
        kind = ActionKind(kind)
    if kind == ActionKind.REVERSIBLE:
        return ConfirmationPolicy.UNDO_TOAST
    return ConfirmationPolicy.MODAL_CONFIRM


def audit_screen_states(spec: ScreenSpec) -> StateAuditReport:
    seen: set[ScreenState] = set()
    covered: list[ScreenState] = []
    violations: list[str] = []

    for s in spec.states:
        if s.state in seen:
            violations.append(f"duplicate-state:{s.state.value}")
        else:
            seen.add(s.state)
            covered.append(s.state)

        if not s.renders_ui:
            violations.append(f"unrendered-state:{s.state.value}")
        if not s.shows_status:
            violations.append(f"hidden-status:{s.state.value}")
        if s.state == ScreenState.LOADING and not s.deterministic_progress:
            violations.append("nondeterministic-progress:loading")
        if s.state == ScreenState.ERROR:
            if not s.preserves_input:
                violations.append("lost-input-on-error")
            if not s.offers_recovery:
                violations.append("missing-error-recovery")
        if s.state == ScreenState.EMPTY and not s.offers_recovery:
            violations.append("missing-empty-action")

    missing = tuple(req for req in REQUIRED_STATES if req not in seen)
    for m in missing:
        violations.append(f"missing-state:{m.value}")

    for action in spec.actions:
        if not action.disables_while_in_flight:
            violations.append(f"missing-double-submit-guard:{action.name}")
        if (
            action.kind == ActionKind.REVERSIBLE
            and action.confirmation == ConfirmationPolicy.MODAL_CONFIRM
        ):
            violations.append(f"unnecessary-modal-confirm:{action.name}")
        elif (
            action.kind == ActionKind.IRREVERSIBLE
            and action.confirmation != ConfirmationPolicy.MODAL_CONFIRM
        ):
            violations.append(f"missing-irreversible-confirm:{action.name}")

    tup = tuple(violations)
    return StateAuditReport(
        name=spec.name,
        covered_states=tuple(covered),
        missing_states=missing,
        violations=tup,
        score=max(0, 100 - 15 * len(tup)),
        passed=not tup,
    )


def audit_screen_suite(specs: list[ScreenSpec]) -> AuditSuiteReport:
    reports = tuple(audit_screen_states(s) for s in specs)
    failing = tuple(r.name for r in reports if not r.passed)
    return AuditSuiteReport(reports=reports, failing_names=failing, passed=not failing)


class ScreenController:
    def __init__(self, initial_items: tuple[str, ...] | list[str] = ()) -> None:
        self._items: tuple[str, ...] = tuple(initial_items)
        self._state: ScreenState = (
            ScreenState.POPULATED if self._items else ScreenState.EMPTY
        )
        self._draft_input: dict[str, str] = {}
        self._in_flight_action: str | None = None
        self._in_flight_kind: ActionKind | None = None
        self._in_flight_is_load: bool = False
        self._status_message: str = (
            f"Showing {len(self._items)} items" if self._items else "No items yet"
        )
        self._progress: float | None = None
        self._error_message: str | None = None
        self._undo_stack: list[UndoRecord] = []
        self._confirmation_required: bool = False
        self._pre_action_items: tuple[str, ...] = self._items
        self._pre_action_state: ScreenState = self._state

    def snapshot(self) -> ScreenSnapshot:
        return ScreenSnapshot(
            state=self._state,
            items=self._items,
            draft_input=dict(self._draft_input),
            in_flight_action=self._in_flight_action,
            status_message=self._status_message,
            progress=self._progress,
            error_message=self._error_message,
            undo_available=bool(self._undo_stack),
            confirmation_required=self._confirmation_required,
        )

    def set_draft(self, field: str, value: str) -> ScreenSnapshot:
        key = _validate_non_empty(field, "field")
        self._draft_input[key] = str(value)
        return self.snapshot()

    def begin_load(
        self, *, progress: float = 0.0, status: str = "Loading..."
    ) -> ScreenSnapshot:
        if self._in_flight_action is not None:
            raise DoubleSubmitError(
                f"Cannot start load while {self._in_flight_action!r} is in flight"
            )
        p = _validate_progress(progress)
        msg = _validate_non_empty(status, "status")
        self._in_flight_action = "__load__"
        self._in_flight_is_load = True
        self._in_flight_kind = None
        self._state = ScreenState.LOADING
        self._progress = p
        self._status_message = msg
        self._error_message = None
        self._confirmation_required = False
        return self.snapshot()

    def update_progress(
        self,
        progress: float,
        *,
        partial_items: list[str] | tuple[str, ...] | None = None,
        status: str | None = None,
    ) -> ScreenSnapshot:
        if self._in_flight_action is None or self._state not in (
            ScreenState.LOADING,
            ScreenState.PARTIAL,
        ):
            raise ValueError("update_progress requires an active LOADING or PARTIAL state")
        p = _validate_progress(progress)
        if self._progress is not None and p < self._progress:
            raise ValueError(
                f"progress cannot regress from {self._progress} to {p}"
            )
        self._progress = p
        if status is not None:
            self._status_message = _validate_non_empty(status, "status")
        if partial_items is not None:
            items_tuple = tuple(partial_items)
            self._items = items_tuple
            if items_tuple and p < 1.0:
                self._state = ScreenState.PARTIAL
                if status is None:
                    self._status_message = f"Loaded {len(items_tuple)} partial items..."
        return self.snapshot()

    def complete_load(self, items: list[str] | tuple[str, ...]) -> ScreenSnapshot:
        if not self._in_flight_is_load or self._in_flight_action is None:
            raise ValueError("complete_load requires an active load")
        self._items = tuple(items)
        self._state = ScreenState.POPULATED if self._items else ScreenState.EMPTY
        self._in_flight_action = None
        self._in_flight_is_load = False
        self._progress = None
        self._error_message = None
        self._confirmation_required = False
        self._status_message = (
            f"Showing {len(self._items)} items" if self._items else "No items found"
        )
        return self.snapshot()

    def begin_submit(
        self,
        action_name: str,
        *,
        kind: ActionKind = ActionKind.REVERSIBLE,
        confirmed: bool = False,
    ) -> ScreenSnapshot:
        name = _validate_non_empty(action_name, "action_name")
        if not isinstance(kind, ActionKind):
            kind = ActionKind(kind)
        if self._in_flight_action is not None:
            raise DoubleSubmitError(
                f"Action {self._in_flight_action!r} is already in flight"
            )
        if kind == ActionKind.IRREVERSIBLE and not confirmed:
            self._confirmation_required = True
            self._status_message = f"Confirm irreversible action: {name}"
            return self.snapshot()

        self._pre_action_items = self._items
        self._pre_action_state = (
            ScreenState.POPULATED if self._items else ScreenState.EMPTY
        )
        self._in_flight_action = name
        self._in_flight_is_load = False
        self._in_flight_kind = kind
        self._state = ScreenState.LOADING
        self._progress = 0.0
        self._error_message = None
        self._confirmation_required = False
        self._status_message = f"Submitting {name}..."
        return self.snapshot()

    def complete_submit(
        self, new_items: list[str] | tuple[str, ...], *, clear_draft: bool = True
    ) -> ScreenSnapshot:
        if self._in_flight_action is None or self._in_flight_is_load:
            raise ValueError("complete_submit requires an active submit action")
        action_name = self._in_flight_action
        kind = self._in_flight_kind
        self._items = tuple(new_items)
        self._state = ScreenState.POPULATED if self._items else ScreenState.EMPTY
        if kind == ActionKind.REVERSIBLE:
            self._undo_stack.append(
                UndoRecord(
                    action_name=action_name,
                    previous_items=self._pre_action_items,
                    previous_state=self._pre_action_state,
                )
            )
        else:
            # Irreversible mutations invalidate prior undo history.
            self._undo_stack.clear()
        if clear_draft:
            self._draft_input.clear()
        self._in_flight_action = None
        self._in_flight_kind = None
        self._progress = None
        self._error_message = None
        self._confirmation_required = False
        self._status_message = f"Completed {action_name}"
        return self.snapshot()

    def fail(self, error_message: str) -> ScreenSnapshot:
        if self._in_flight_action is None:
            raise ValueError("fail requires an active in-flight load or submit")
        msg = _validate_non_empty(error_message, "error_message")
        self._in_flight_action = None
        self._in_flight_is_load = False
        self._in_flight_kind = None
        self._progress = None
        self._state = ScreenState.ERROR
        self._error_message = msg
        self._status_message = msg
        self._confirmation_required = False
        return self.snapshot()

    def undo(self) -> ScreenSnapshot:
        if self._in_flight_action is not None:
            raise ValueError("cannot undo while an action is in flight")
        if not self._undo_stack:
            raise ValueError("no undoable action available")
        record = self._undo_stack.pop()
        self._items = record.previous_items
        self._state = ScreenState.POPULATED if self._items else ScreenState.EMPTY
        self._error_message = None
        self._confirmation_required = False
        self._status_message = f"Undid {record.action_name}"
        return self.snapshot()
