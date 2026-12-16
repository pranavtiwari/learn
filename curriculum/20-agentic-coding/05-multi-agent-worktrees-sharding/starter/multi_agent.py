"""Lesson 20-05: multi-agent task sharding, worktrees & review gates (starter).

Implement normalize_repo_path, paths_overlap, schedule_waves,
allocate_token_budgets, build_worker_brief, merge_worker_patches, and
ReviewerGate per README section 2. Dataclasses, enums, exceptions, and
estimate_tokens are provided.
"""

from __future__ import annotations

import posixpath
from dataclasses import dataclass
from enum import Enum


class WorkspaceMode(str, Enum):
    INHERIT = "inherit"
    BRANCH = "branch"
    SHARE = "share"


class ReviewVerdict(str, Enum):
    APPROVED = "approved"
    CHANGES_REQUESTED = "changes_requested"


class CycleError(ValueError):
    """Raised when task dependencies contain a cycle."""


class OwnershipConflictError(ValueError):
    """Raised when parallel tasks collide on shared-workspace write paths."""


class MergeConflictError(ValueError):
    """Raised when worker patches modify overlapping base line ranges."""

    def __init__(self, message: str, conflicts: tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.conflicts = conflicts


class ReviewerGateError(PermissionError):
    """Raised when landing patches without independent reviewer sign-off."""


def estimate_tokens(text: str) -> int:
    """Deterministic char-based token estimate (~4 chars/token)."""
    if not text:
        return 0
    return (len(text) + 3) // 4


def _validate_non_empty(value: str, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    return value


def normalize_repo_path(path: str) -> str:
    """Normalize a relative POSIX repository path, rejecting traversal/abs paths."""
    _validate_non_empty(path, "repo path")
    if path.startswith("/"):
        raise ValueError(f"repo path must be relative, got {path!r}")
    norm = posixpath.normpath(path.strip())
    if norm == ".." or norm.startswith("../"):
        raise ValueError(f"repo path must not escape workspace: {path!r}")
    return norm


@dataclass(frozen=True)
class TaskNode:
    task_id: str
    role: str
    goal: str
    depends_on: tuple[str, ...] = ()
    owned_paths: tuple[str, ...] = ()
    workspace: WorkspaceMode = WorkspaceMode.INHERIT
    deliverables: tuple[str, ...] = ()
    verify_commands: tuple[str, ...] = ()
    estimated_tokens: int = 4000

    def __post_init__(self) -> None:
        _validate_non_empty(self.task_id, "task_id")
        _validate_non_empty(self.role, "role")
        _validate_non_empty(self.goal, "goal")
        if self.estimated_tokens <= 0:
            raise ValueError("estimated_tokens must be positive")
        if not isinstance(self.workspace, WorkspaceMode):
            object.__setattr__(self, "workspace", WorkspaceMode(self.workspace))
        object.__setattr__(self, "depends_on", tuple(self.depends_on))
        object.__setattr__(
            self,
            "owned_paths",
            tuple(normalize_repo_path(p) for p in self.owned_paths),
        )
        object.__setattr__(self, "deliverables", tuple(self.deliverables))
        object.__setattr__(self, "verify_commands", tuple(self.verify_commands))


@dataclass(frozen=True)
class WorkerBrief:
    task_id: str
    role: str
    workspace: WorkspaceMode
    token_budget: int
    used_tokens: int
    prompt: str
    trimmed_context_items: tuple[str, ...]


@dataclass(frozen=True)
class BudgetAllocation:
    total_budget: int
    per_task_budgets: dict[str, int]
    unused_budget: int


@dataclass(frozen=True)
class LineHunk:
    path: str
    start_line: int
    end_line: int
    replacement_lines: tuple[str, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "path", normalize_repo_path(self.path))
        if self.start_line < 1 or self.end_line < self.start_line:
            raise ValueError(
                f"invalid 1-based inclusive line range [{self.start_line}, {self.end_line}]"
            )
        object.__setattr__(self, "replacement_lines", tuple(self.replacement_lines))


@dataclass(frozen=True)
class WorkerPatch:
    task_id: str
    worker_id: str
    hunks: tuple[LineHunk, ...]

    def __post_init__(self) -> None:
        _validate_non_empty(self.task_id, "task_id")
        _validate_non_empty(self.worker_id, "worker_id")
        object.__setattr__(self, "hunks", tuple(self.hunks))


@dataclass(frozen=True)
class ReviewReport:
    reviewer_id: str
    target_task_id: str
    verdict: ReviewVerdict
    findings: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _validate_non_empty(self.reviewer_id, "reviewer_id")
        _validate_non_empty(self.target_task_id, "target_task_id")
        if not isinstance(self.verdict, ReviewVerdict):
            object.__setattr__(self, "verdict", ReviewVerdict(self.verdict))
        object.__setattr__(self, "findings", tuple(self.findings))


def paths_overlap(path_a: str, path_b: str) -> bool:
    raise NotImplementedError("TODO: implement paths_overlap")


def schedule_waves(
    tasks: list[TaskNode] | tuple[TaskNode, ...],
) -> tuple[tuple[TaskNode, ...], ...]:
    raise NotImplementedError("TODO: implement schedule_waves")


def allocate_token_budgets(
    tasks: list[TaskNode] | tuple[TaskNode, ...],
    total_budget: int,
    *,
    min_per_task: int = 1000,
) -> BudgetAllocation:
    raise NotImplementedError("TODO: implement allocate_token_budgets")


def build_worker_brief(
    task: TaskNode,
    *,
    token_budget: int,
    context_snippets: tuple[tuple[str, int], ...] = (),
    coordinator_history: tuple[str, ...] = (),
) -> WorkerBrief:
    raise NotImplementedError("TODO: implement build_worker_brief")


def merge_worker_patches(
    base_files: dict[str, tuple[str, ...] | list[str]],
    patches: list[WorkerPatch] | tuple[WorkerPatch, ...],
) -> dict[str, tuple[str, ...]]:
    raise NotImplementedError("TODO: implement merge_worker_patches")


class ReviewerGate:
    def verify_landing(
        self,
        patches: list[WorkerPatch] | tuple[WorkerPatch, ...],
        reviews: list[ReviewReport] | tuple[ReviewReport, ...],
    ) -> tuple[str, ...]:
        raise NotImplementedError("TODO: implement ReviewerGate.verify_landing")
