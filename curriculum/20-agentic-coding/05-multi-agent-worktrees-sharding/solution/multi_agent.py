"""Lesson 20-05: multi-agent task sharding, worktrees & review gates (solution)."""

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
    a = normalize_repo_path(path_a)
    b = normalize_repo_path(path_b)
    if a == b or a == "." or b == ".":
        return True
    return b.startswith(a + "/") or a.startswith(b + "/")


def _tasks_collide_in_wave(a: TaskNode, b: TaskNode) -> str | None:
    if not a.owned_paths or not b.owned_paths:
        return None
    if a.workspace != WorkspaceMode.INHERIT and b.workspace != WorkspaceMode.INHERIT:
        return None
    for pa in a.owned_paths:
        for pb in b.owned_paths:
            if paths_overlap(pa, pb):
                return f"{a.task_id}({pa}) vs {b.task_id}({pb})"
    return None


def schedule_waves(
    tasks: list[TaskNode] | tuple[TaskNode, ...],
) -> tuple[tuple[TaskNode, ...], ...]:
    if not tasks:
        return ()

    by_id: dict[str, TaskNode] = {}
    for task in tasks:
        if task.task_id in by_id:
            raise ValueError(f"duplicate task_id: {task.task_id!r}")
        by_id[task.task_id] = task

    dependents: dict[str, list[str]] = {tid: [] for tid in by_id}
    in_degree: dict[str, int] = {}
    for tid, task in by_id.items():
        unique_deps = set(task.depends_on)
        for dep in unique_deps:
            if dep not in by_id:
                raise ValueError(f"task {tid!r} depends on unknown task {dep!r}")
            if dep == tid:
                raise CycleError(f"task {tid!r} cannot depend on itself")
            dependents[dep].append(tid)
        in_degree[tid] = len(unique_deps)

    ready = sorted(tid for tid, deg in in_degree.items() if deg == 0)
    waves: list[tuple[TaskNode, ...]] = []
    scheduled_count = 0

    while ready:
        wave_nodes = tuple(by_id[tid] for tid in ready)
        for i in range(len(wave_nodes)):
            for j in range(i + 1, len(wave_nodes)):
                collision = _tasks_collide_in_wave(wave_nodes[i], wave_nodes[j])
                if collision is not None:
                    raise OwnershipConflictError(
                        f"shared-workspace write conflict in wave: {collision}; use branch/share worktree isolation"
                    )
        waves.append(wave_nodes)
        scheduled_count += len(wave_nodes)

        next_ready: list[str] = []
        for tid in ready:
            for dep_tid in dependents[tid]:
                in_degree[dep_tid] -= 1
                if in_degree[dep_tid] == 0:
                    next_ready.append(dep_tid)
        ready = sorted(next_ready)

    if scheduled_count != len(by_id):
        raise CycleError("task dependency graph contains a cycle")

    return tuple(waves)


def allocate_token_budgets(
    tasks: list[TaskNode] | tuple[TaskNode, ...],
    total_budget: int,
    *,
    min_per_task: int = 1000,
) -> BudgetAllocation:
    if total_budget < 0 or min_per_task <= 0:
        raise ValueError("total_budget must be >= 0 and min_per_task must be > 0")
    if not tasks:
        return BudgetAllocation(
            total_budget=total_budget,
            per_task_budgets={},
            unused_budget=total_budget,
        )

    seen: set[str] = set()
    for task in tasks:
        if task.task_id in seen:
            raise ValueError(f"duplicate task_id: {task.task_id!r}")
        seen.add(task.task_id)

    baseline = len(tasks) * min_per_task
    if total_budget < baseline:
        raise ValueError(
            f"total_budget ({total_budget}) < minimum required ({baseline})"
        )

    pool = total_budget - baseline
    weights = {t.task_id: max(1, t.estimated_tokens) for t in tasks}
    total_weight = sum(weights.values())

    per_task: dict[str, int] = {}
    remainders: list[tuple[int, str]] = []
    distributed = 0
    for tid in sorted(weights.keys()):
        num = pool * weights[tid]
        extra = num // total_weight
        per_task[tid] = min_per_task + extra
        distributed += extra
        remainders.append((-(num % total_weight), tid))

    leftover = pool - distributed
    remainders.sort()
    for idx in range(leftover):
        _, tid = remainders[idx]
        per_task[tid] += 1

    return BudgetAllocation(
        total_budget=total_budget,
        per_task_budgets=per_task,
        unused_budget=0,
    )


def build_worker_brief(
    task: TaskNode,
    *,
    token_budget: int,
    context_snippets: tuple[tuple[str, int], ...] = (),
    coordinator_history: tuple[str, ...] = (),
) -> WorkerBrief:
    # Coordinator conversation history is intentionally excluded so workers
    # start with fresh, self-contained context rather than parent transcript bloat.
    _ = coordinator_history

    if not task.deliverables:
        raise ValueError(f"task {task.task_id!r} must specify at least one deliverable")
    if not task.verify_commands:
        raise ValueError(
            f"task {task.task_id!r} must specify at least one verify command"
        )
    if token_budget <= 0:
        raise ValueError("token_budget must be positive")

    owned = ", ".join(task.owned_paths) if task.owned_paths else "read-only (none)"
    header_lines = [
        f"Task: {task.task_id} ({task.role})",
        f"Workspace: {task.workspace.value}",
        f"Goal: {task.goal}",
        f"Owned Paths: {owned}",
        "Deliverables:",
        *[f"- {d}" for d in task.deliverables],
        "Verify Commands:",
        *[f"- {cmd}" for cmd in task.verify_commands],
    ]
    header = "\n".join(header_lines)
    used_tokens = estimate_tokens(header)
    if used_tokens > token_budget:
        raise ValueError(
            f"token_budget ({token_budget}) too small for brief header ({used_tokens})"
        )

    included: list[str] = []
    for snippet_text, snippet_cost in context_snippets:
        if snippet_cost < 0:
            raise ValueError("context snippet token cost must be >= 0")
        if used_tokens + snippet_cost <= token_budget:
            included.append(snippet_text)
            used_tokens += snippet_cost

    prompt = header
    if included:
        prompt = header + "\nContext:\n" + "\n".join(f"- {s}" for s in included)

    return WorkerBrief(
        task_id=task.task_id,
        role=task.role,
        workspace=task.workspace,
        token_budget=token_budget,
        used_tokens=used_tokens,
        prompt=prompt,
        trimmed_context_items=tuple(included),
    )


def merge_worker_patches(
    base_files: dict[str, tuple[str, ...] | list[str]],
    patches: list[WorkerPatch] | tuple[WorkerPatch, ...],
) -> dict[str, tuple[str, ...]]:
    merged: dict[str, list[str]] = {
        normalize_repo_path(path): list(lines) for path, lines in base_files.items()
    }

    hunks_by_path: dict[str, list[tuple[LineHunk, str, str]]] = {}
    for patch in patches:
        for hunk in patch.hunks:
            if hunk.path not in merged:
                raise KeyError(f"unknown base file in patch: {hunk.path!r}")
            line_count = len(merged[hunk.path])
            if hunk.end_line > line_count:
                raise ValueError(
                    f"hunk [{hunk.start_line}, {hunk.end_line}] exceeds {hunk.path!r} length {line_count}"
                )
            hunks_by_path.setdefault(hunk.path, []).append(
                (hunk, patch.task_id, patch.worker_id)
            )

    conflicts: list[str] = []
    for path, entries in sorted(hunks_by_path.items()):
        ordered = sorted(entries, key=lambda e: (e[0].start_line, e[0].end_line, e[1]))
        for i in range(len(ordered)):
            ha, ta, _ = ordered[i]
            for j in range(i + 1, len(ordered)):
                hb, tb, _ = ordered[j]
                if max(ha.start_line, hb.start_line) <= min(ha.end_line, hb.end_line):
                    conflicts.append(
                        f"{path}: {ta}[{ha.start_line}-{ha.end_line}] overlaps {tb}[{hb.start_line}-{hb.end_line}]"
                    )

    if conflicts:
        raise MergeConflictError(
            "overlapping worker patch hunks detected: " + "; ".join(conflicts),
            conflicts=tuple(conflicts),
        )

    for path, entries in hunks_by_path.items():
        lines = merged[path]
        for hunk, _, _ in sorted(
            entries, key=lambda e: (e[0].start_line, e[0].end_line), reverse=True
        ):
            lines[hunk.start_line - 1 : hunk.end_line] = list(hunk.replacement_lines)

    return {path: tuple(lines) for path, lines in merged.items()}


class ReviewerGate:
    def verify_landing(
        self,
        patches: list[WorkerPatch] | tuple[WorkerPatch, ...],
        reviews: list[ReviewReport] | tuple[ReviewReport, ...],
    ) -> tuple[str, ...]:
        for review in reviews:
            if review.verdict == ReviewVerdict.APPROVED and review.findings:
                raise ValueError(
                    f"approved review for {review.target_task_id!r} cannot contain unresolved findings"
                )

        approved_ids: list[str] = []
        missing: list[str] = []
        for patch in patches:
            has_independent_approval = any(
                r.target_task_id == patch.task_id
                and r.verdict == ReviewVerdict.APPROVED
                and r.reviewer_id != patch.worker_id
                for r in reviews
            )
            if not has_independent_approval:
                missing.append(patch.task_id)
            else:
                approved_ids.append(patch.task_id)

        if missing:
            raise ReviewerGateError(
                "independent reviewer approval required before landing: "
                + ", ".join(missing)
            )
        return tuple(approved_ids)
