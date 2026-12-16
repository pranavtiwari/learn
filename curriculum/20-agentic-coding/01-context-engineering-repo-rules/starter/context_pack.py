"""Lesson 20-01: context engineering, repo rules & task spec auditing (starter).

Implement merge_repo_rules, estimate_tokens, slice_file_lines, pack_context,
and audit_task_spec per README section 2. Dataclasses and enums are provided.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum


class RuleScope(str, Enum):
    GLOBAL = "global"
    WORKSPACE = "workspace"
    SCOPED = "scoped"


SCOPE_PRECEDENCE: dict[RuleScope, int] = {
    RuleScope.GLOBAL: 0,
    RuleScope.WORKSPACE: 1,
    RuleScope.SCOPED: 2,
}


def _validate_non_empty(value: str, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value


@dataclass(frozen=True)
class RuleDocument:
    rule_id: str
    scope: RuleScope
    source_path: str
    globs: tuple[str, ...] = ()
    directives: dict[str, str] = field(default_factory=dict)
    instructions: tuple[str, ...] = ()
    priority: int = 0

    def __post_init__(self) -> None:
        _validate_non_empty(self.rule_id, "rule_id")
        _validate_non_empty(self.source_path, "source_path")
        if not isinstance(self.scope, RuleScope):
            object.__setattr__(self, "scope", RuleScope(self.scope))
        object.__setattr__(self, "globs", tuple(self.globs))
        object.__setattr__(self, "directives", dict(self.directives))
        object.__setattr__(self, "instructions", tuple(self.instructions))


@dataclass(frozen=True)
class MergedRuleSet:
    applied_rules: tuple[RuleDocument, ...]
    ignored_rules: tuple[RuleDocument, ...]
    directives: dict[str, str]
    sources_by_key: dict[str, str]
    instructions: tuple[str, ...]


@dataclass(frozen=True)
class CodeSlice:
    path: str
    start_line: int
    end_line: int
    content: str
    pinned: bool = False
    modified: bool = False
    opened: bool = False

    def __post_init__(self) -> None:
        _validate_non_empty(self.path, "path")
        if self.start_line < 1 or self.end_line < self.start_line:
            raise ValueError(
                f"invalid line range [{self.start_line}, {self.end_line}]"
            )


@dataclass(frozen=True)
class ScoredSlice:
    slice: CodeSlice
    score: float
    estimated_tokens: int
    matched_terms: tuple[str, ...]


@dataclass(frozen=True)
class ContextPack:
    selected: tuple[ScoredSlice, ...]
    dropped: tuple[ScoredSlice, ...]
    total_tokens: int
    max_tokens: int
    pinned_overflow: bool


@dataclass(frozen=True)
class TaskSpec:
    title: str
    prompt: str
    target_paths: tuple[str, ...] = ()
    constraints: tuple[str, ...] = ()
    acceptance_checks: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _validate_non_empty(self.title, "title")
        object.__setattr__(self, "target_paths", tuple(self.target_paths))
        object.__setattr__(self, "constraints", tuple(self.constraints))
        object.__setattr__(self, "acceptance_checks", tuple(self.acceptance_checks))


@dataclass(frozen=True)
class TaskAuditReport:
    spec_quality: str
    issues: tuple[str, ...]
    suggestions: tuple[str, ...]
    score: int
    passed: bool


def merge_repo_rules(
    rules: list[RuleDocument] | tuple[RuleDocument, ...],
    target_paths: list[str] | tuple[str, ...] = (),
) -> MergedRuleSet:
    raise NotImplementedError("TODO: implement merge_repo_rules")


def estimate_tokens(text: str) -> int:
    raise NotImplementedError("TODO: implement estimate_tokens")


def slice_file_lines(
    path: str,
    text: str,
    start_line: int,
    end_line: int,
    *,
    pinned: bool = False,
    modified: bool = False,
    opened: bool = False,
) -> CodeSlice:
    raise NotImplementedError("TODO: implement slice_file_lines")


def pack_context(
    candidates: list[CodeSlice] | tuple[CodeSlice, ...],
    query: str,
    *,
    max_tokens: int,
    active_paths: list[str] | tuple[str, ...] = (),
) -> ContextPack:
    raise NotImplementedError("TODO: implement pack_context")


def audit_task_spec(spec: TaskSpec) -> TaskAuditReport:
    raise NotImplementedError("TODO: implement audit_task_spec")
