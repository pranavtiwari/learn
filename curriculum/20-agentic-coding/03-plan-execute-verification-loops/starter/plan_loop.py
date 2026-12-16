"""Lesson 20-03: plan-execute workflows & automated verification gates (starter).

Implement PlanExecutor and PlanSpec validation per README section 2.
Enums, exceptions, and frozen dataclasses are provided.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class WorkflowPhase(str, Enum):
    PLAN = "plan"
    EXECUTE = "execute"
    HANDBACK = "handback"
    DONE = "done"


class ActionType(str, Enum):
    READ_FILE = "read_file"
    SEARCH = "search"
    EDIT_FILE = "edit_file"
    EXEC_WRITE = "exec_write"
    RUN_VERIFY = "run_verify"


class PhaseViolationError(RuntimeError):
    """Raised when an operation is attempted in an incompatible workflow phase."""


class ScopeDriftError(RuntimeError):
    """Raised when edits or claimed files diverge from the approved plan."""


class VerificationGateError(RuntimeError):
    """Raised when finishing with unverified edits or incomplete verification."""


def _validate_non_empty(value: str, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value


def _normalize_path(raw: str) -> str:
    cleaned = _validate_non_empty(raw, "path").replace("\\", "/").strip()
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned


@dataclass(frozen=True)
class PlanStep:
    step_id: str
    description: str
    target_files: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _validate_non_empty(self.step_id, "step_id")
        _validate_non_empty(self.description, "description")
        object.__setattr__(
            self, "target_files", tuple(_normalize_path(p) for p in self.target_files)
        )


@dataclass(frozen=True)
class PlanSpec:
    goal: str
    steps: tuple[PlanStep, ...]
    target_files: tuple[str, ...]
    verification_commands: tuple[str, ...]
    replan_if: tuple[str, ...]

    def __post_init__(self) -> None:
        _validate_non_empty(self.goal, "goal")
        object.__setattr__(self, "steps", tuple(self.steps))
        object.__setattr__(
            self, "target_files", tuple(_normalize_path(p) for p in self.target_files)
        )
        object.__setattr__(
            self,
            "verification_commands",
            tuple(_validate_non_empty(c, "verification_command") for c in self.verification_commands),
        )
        object.__setattr__(
            self,
            "replan_if",
            tuple(_validate_non_empty(r, "replan_if") for r in self.replan_if),
        )
        if not self.steps:
            raise ValueError("PlanSpec.steps must be non-empty")
        if not self.target_files:
            raise ValueError("PlanSpec.target_files must be non-empty")
        if not self.verification_commands:
            raise ValueError("PlanSpec.verification_commands must be non-empty")
        if not self.replan_if:
            raise ValueError("PlanSpec.replan_if must be non-empty")


@dataclass(frozen=True)
class VerificationResult:
    command: str
    passed: bool
    exit_code: int
    failure_signature: str = ""

    def __post_init__(self) -> None:
        _validate_non_empty(self.command, "command")


@dataclass(frozen=True)
class HandbackReport:
    reason: str
    from_phase: WorkflowPhase
    attempt_count: int
    last_failure_signature: str
    modified_files: tuple[str, ...]
    unverified_files: tuple[str, ...]
    summary: str


@dataclass(frozen=True)
class ExecutionSnapshot:
    phase: WorkflowPhase
    plan: PlanSpec | None
    completed_steps: tuple[str, ...]
    modified_files: tuple[str, ...]
    unverified_files: tuple[str, ...]
    fix_attempts: int
    verification_history: tuple[VerificationResult, ...]
    handback_report: HandbackReport | None


class PlanExecutor:
    def __init__(
        self,
        *,
        max_fix_attempts: int = 3,
        repeat_failure_threshold: int = 2,
        allow_scope_expansion: bool = False,
    ) -> None:
        raise NotImplementedError("TODO: implement PlanExecutor.__init__")

    def snapshot(self) -> ExecutionSnapshot:
        raise NotImplementedError("TODO: implement PlanExecutor.snapshot")

    def perform_exploration(self, action: ActionType, path: str = "") -> None:
        raise NotImplementedError("TODO: implement PlanExecutor.perform_exploration")

    def submit_plan(self, plan: PlanSpec) -> ExecutionSnapshot:
        raise NotImplementedError("TODO: implement PlanExecutor.submit_plan")

    def record_edit(
        self, file_path: str, *, step_id: str | None = None
    ) -> ExecutionSnapshot:
        raise NotImplementedError("TODO: implement PlanExecutor.record_edit")

    def record_exec_write(self, command: str) -> ExecutionSnapshot:
        raise NotImplementedError("TODO: implement PlanExecutor.record_exec_write")

    def record_verification(self, result: VerificationResult) -> ExecutionSnapshot:
        raise NotImplementedError("TODO: implement PlanExecutor.record_verification")

    def enter_plan_mode(self, reason: str) -> ExecutionSnapshot:
        raise NotImplementedError("TODO: implement PlanExecutor.enter_plan_mode")

    def finish(
        self, claimed_files: list[str] | tuple[str, ...] = ()
    ) -> ExecutionSnapshot:
        raise NotImplementedError("TODO: implement PlanExecutor.finish")
