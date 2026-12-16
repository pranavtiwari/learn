"""Lesson 19-03: complete UI state coverage & screen controller (starter).

Implement recommend_confirmation, audit_screen_states, audit_screen_suite, and
ScreenController per README section 2. Dataclasses, enums, and DoubleSubmitError
are provided.
"""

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
    raise NotImplementedError("TODO: implement recommend_confirmation")


def audit_screen_states(spec: ScreenSpec) -> StateAuditReport:
    raise NotImplementedError("TODO: implement audit_screen_states")


def audit_screen_suite(specs: list[ScreenSpec]) -> AuditSuiteReport:
    raise NotImplementedError("TODO: implement audit_screen_suite")


class ScreenController:
    def __init__(self, initial_items: tuple[str, ...] | list[str] = ()) -> None:
        raise NotImplementedError("TODO: implement ScreenController.__init__")

    def snapshot(self) -> ScreenSnapshot:
        raise NotImplementedError("TODO: implement ScreenController.snapshot")

    def set_draft(self, field: str, value: str) -> ScreenSnapshot:
        raise NotImplementedError("TODO: implement ScreenController.set_draft")

    def begin_load(self, *, progress: float = 0.0, status: str = "Loading...") -> ScreenSnapshot:
        raise NotImplementedError("TODO: implement ScreenController.begin_load")

    def update_progress(
        self,
        progress: float,
        *,
        partial_items: list[str] | tuple[str, ...] | None = None,
        status: str | None = None,
    ) -> ScreenSnapshot:
        raise NotImplementedError("TODO: implement ScreenController.update_progress")

    def complete_load(self, items: list[str] | tuple[str, ...]) -> ScreenSnapshot:
        raise NotImplementedError("TODO: implement ScreenController.complete_load")

    def begin_submit(
        self,
        action_name: str,
        *,
        kind: ActionKind = ActionKind.REVERSIBLE,
        confirmed: bool = False,
    ) -> ScreenSnapshot:
        raise NotImplementedError("TODO: implement ScreenController.begin_submit")

    def complete_submit(
        self, new_items: list[str] | tuple[str, ...], *, clear_draft: bool = True
    ) -> ScreenSnapshot:
        raise NotImplementedError("TODO: implement ScreenController.complete_submit")

    def fail(self, error_message: str) -> ScreenSnapshot:
        raise NotImplementedError("TODO: implement ScreenController.fail")

    def undo(self) -> ScreenSnapshot:
        raise NotImplementedError("TODO: implement ScreenController.undo")
