"""Lesson 20-03: plan-execute workflows & automated verification gates (solution)."""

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
        if max_fix_attempts < 1:
            raise ValueError("max_fix_attempts must be >= 1")
        if repeat_failure_threshold < 2:
            raise ValueError("repeat_failure_threshold must be >= 2")
        self._max_fix_attempts = max_fix_attempts
        self._repeat_failure_threshold = repeat_failure_threshold
        self._allow_scope_expansion = allow_scope_expansion

        self._phase: WorkflowPhase = WorkflowPhase.PLAN
        self._plan: PlanSpec | None = None
        self._completed_steps: list[str] = []
        self._modified_files: list[str] = []
        self._unverified_files: list[str] = []
        self._fix_attempts: int = 0
        self._failure_counts: dict[str, int] = {}
        self._last_failure_signature: str = ""
        self._verified_commands_since_edit: set[str] = set()
        self._dirty_since_verify: bool = False
        self._verification_history: list[VerificationResult] = []
        self._handback_report: HandbackReport | None = None

    def snapshot(self) -> ExecutionSnapshot:
        return ExecutionSnapshot(
            phase=self._phase,
            plan=self._plan,
            completed_steps=tuple(self._completed_steps),
            modified_files=tuple(self._modified_files),
            unverified_files=tuple(self._unverified_files),
            fix_attempts=self._fix_attempts,
            verification_history=tuple(self._verification_history),
            handback_report=self._handback_report,
        )

    def perform_exploration(self, action: ActionType, path: str = "") -> None:
        if self._phase not in (WorkflowPhase.PLAN, WorkflowPhase.EXECUTE):
            raise PhaseViolationError(
                f"exploration not allowed in phase {self._phase.value}"
            )
        if action not in (ActionType.READ_FILE, ActionType.SEARCH):
            raise PhaseViolationError(
                f"action '{action.value}' is not read-only exploration"
            )
        _ = path

    def submit_plan(self, plan: PlanSpec) -> ExecutionSnapshot:
        if self._phase not in (WorkflowPhase.PLAN, WorkflowPhase.HANDBACK):
            raise PhaseViolationError(
                f"cannot submit plan in phase {self._phase.value}"
            )
        self._plan = plan
        self._phase = WorkflowPhase.EXECUTE
        self._completed_steps.clear()
        self._fix_attempts = 0
        self._failure_counts.clear()
        self._last_failure_signature = ""
        self._verified_commands_since_edit.clear()
        self._handback_report = None
        return self.snapshot()

    def _require_execute(self, op: str) -> PlanSpec:
        if self._phase != WorkflowPhase.EXECUTE or self._plan is None:
            raise PhaseViolationError(
                f"{op} requires EXECUTE phase, currently in {self._phase.value}"
            )
        return self._plan

    def record_edit(
        self, file_path: str, *, step_id: str | None = None
    ) -> ExecutionSnapshot:
        plan = self._require_execute("record_edit")
        norm = _normalize_path(file_path)

        if not self._allow_scope_expansion and norm not in plan.target_files:
            raise ScopeDriftError(
                f"edit target '{norm}' is outside approved plan target_files"
            )

        if step_id is not None:
            valid_ids = {s.step_id for s in plan.steps}
            if step_id not in valid_ids:
                raise ValueError(f"unknown step_id '{step_id}'")
            if step_id not in self._completed_steps:
                self._completed_steps.append(step_id)

        if norm not in self._modified_files:
            self._modified_files.append(norm)
        if norm not in self._unverified_files:
            self._unverified_files.append(norm)

        self._verified_commands_since_edit.clear()
        self._dirty_since_verify = True
        return self.snapshot()

    def record_exec_write(self, command: str) -> ExecutionSnapshot:
        self._require_execute("record_exec_write")
        _validate_non_empty(command, "command")
        self._verified_commands_since_edit.clear()
        self._dirty_since_verify = True
        return self.snapshot()

    def record_verification(self, result: VerificationResult) -> ExecutionSnapshot:
        plan = self._require_execute("record_verification")
        self._verification_history.append(result)

        if result.passed:
            if result.command in plan.verification_commands:
                self._verified_commands_since_edit.add(result.command)
                if set(plan.verification_commands).issubset(
                    self._verified_commands_since_edit
                ):
                    self._unverified_files.clear()
                    self._dirty_since_verify = False
            return self.snapshot()

        self._fix_attempts += 1
        sig = (
            result.failure_signature.strip()
            or f"exit:{result.exit_code}:{result.command}"
        )
        self._last_failure_signature = sig
        self._failure_counts[sig] = self._failure_counts.get(sig, 0) + 1

        if self._failure_counts[sig] >= self._repeat_failure_threshold:
            self._phase = WorkflowPhase.HANDBACK
            self._handback_report = HandbackReport(
                reason="repeated-failure-signature",
                from_phase=WorkflowPhase.EXECUTE,
                attempt_count=self._fix_attempts,
                last_failure_signature=sig,
                modified_files=tuple(self._modified_files),
                unverified_files=tuple(self._unverified_files),
                summary=(
                    f"repeated failure signature '{sig}' occurred "
                    f"{self._failure_counts[sig]} times; returning to PLAN"
                ),
            )
        elif self._fix_attempts >= self._max_fix_attempts:
            self._phase = WorkflowPhase.HANDBACK
            self._handback_report = HandbackReport(
                reason="max-fix-attempts",
                from_phase=WorkflowPhase.EXECUTE,
                attempt_count=self._fix_attempts,
                last_failure_signature=sig,
                modified_files=tuple(self._modified_files),
                unverified_files=tuple(self._unverified_files),
                summary=(
                    f"reached max_fix_attempts ({self._max_fix_attempts}); "
                    f"returning to PLAN"
                ),
            )
        return self.snapshot()

    def enter_plan_mode(self, reason: str) -> ExecutionSnapshot:
        self._require_execute("enter_plan_mode")
        _validate_non_empty(reason, "reason")
        self._phase = WorkflowPhase.HANDBACK
        self._handback_report = HandbackReport(
            reason="manual-replan",
            from_phase=WorkflowPhase.EXECUTE,
            attempt_count=self._fix_attempts,
            last_failure_signature=self._last_failure_signature,
            modified_files=tuple(self._modified_files),
            unverified_files=tuple(self._unverified_files),
            summary=reason,
        )
        return self.snapshot()

    def finish(
        self, claimed_files: list[str] | tuple[str, ...] = ()
    ) -> ExecutionSnapshot:
        plan = self._require_execute("finish")
        for raw in claimed_files:
            norm = _normalize_path(raw)
            if norm not in self._modified_files:
                raise ScopeDriftError(
                    f"claimed file '{norm}' was not actually modified"
                )

        required_cmds = set(plan.verification_commands)
        if (
            self._unverified_files
            or self._dirty_since_verify
            or not required_cmds.issubset(self._verified_commands_since_edit)
        ):
            raise VerificationGateError(
                "cannot finish before all plan verification commands pass after the latest edit"
            )

        self._phase = WorkflowPhase.DONE
        return self.snapshot()
