"""Lesson 20-01: context engineering, repo rules & task spec auditing (solution)."""

from __future__ import annotations

import fnmatch
import math
import re
from dataclasses import dataclass, field
from enum import Enum
from pathlib import PurePosixPath


class RuleScope(str, Enum):
    GLOBAL = "global"
    WORKSPACE = "workspace"
    SCOPED = "scoped"


SCOPE_PRECEDENCE: dict[RuleScope, int] = {
    RuleScope.GLOBAL: 0,
    RuleScope.WORKSPACE: 1,
    RuleScope.SCOPED: 2,
}

_VAGUE_WORDS: frozenset[str] = frozenset(
    {
        "fix",
        "improve",
        "better",
        "clean",
        "cleanup",
        "refactor",
        "broken",
        "something",
        "stuff",
        "things",
    }
)
_PRONOUN_WORDS: frozenset[str] = frozenset({"this", "that", "it", "they", "them"})
_VERIFY_KEYWORDS: frozenset[str] = frozenset(
    {
        "test",
        "tests",
        "assert",
        "pytest",
        "unittest",
        "verify",
        "lint",
        "check",
        "pass",
    }
)
_PATH_HINT_RE = re.compile(
    r"(?:[A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+|\b[A-Za-z0-9_-]+\.(?:py|go|rs|ts|tsx|js|md|yaml|json)\b)"
)


def _validate_non_empty(value: str, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value


def _normalize_path(raw: str) -> str:
    cleaned = raw.replace("\\", "/").strip()
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned


def _glob_matches(path: str, pattern: str) -> bool:
    norm_path = _normalize_path(path)
    norm_pat = _normalize_path(pattern)
    if not norm_pat:
        return False
    if fnmatch.fnmatchcase(norm_path, norm_pat):
        return True
    if norm_pat.startswith("**/"):
        tail = norm_pat[3:]
        if fnmatch.fnmatchcase(norm_path, tail) or fnmatch.fnmatchcase(
            norm_path, "*/" + tail
        ):
            return True
    if "/" not in norm_pat:
        return fnmatch.fnmatchcase(PurePosixPath(norm_path).name, norm_pat)
    return False


def _tokenize(text: str) -> set[str]:
    return {tok for tok in re.findall(r"[a-z0-9_]+", text.lower()) if len(tok) >= 2}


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
    norm_targets = [_normalize_path(p) for p in target_paths if p.strip()]
    active: list[RuleDocument] = []
    ignored: list[RuleDocument] = []

    for rule in rules:
        if rule.scope in (RuleScope.GLOBAL, RuleScope.WORKSPACE):
            active.append(rule)
        else:
            if norm_targets and any(
                _glob_matches(t, pat) for t in norm_targets for pat in rule.globs
            ):
                active.append(rule)
            else:
                ignored.append(rule)

    def _sort_key(r: RuleDocument) -> tuple[int, int, str, str]:
        return (
            SCOPE_PRECEDENCE[r.scope],
            r.priority,
            _normalize_path(r.source_path),
            r.rule_id,
        )

    active.sort(key=_sort_key)
    ignored.sort(key=_sort_key)

    directives: dict[str, str] = {}
    sources_by_key: dict[str, str] = {}
    seen_instructions: set[str] = set()
    instructions: list[str] = []

    for rule in active:
        for key, value in rule.directives.items():
            directives[key] = value
            sources_by_key[key] = rule.rule_id
        for line in rule.instructions:
            if line not in seen_instructions:
                seen_instructions.add(line)
                instructions.append(line)

    return MergedRuleSet(
        applied_rules=tuple(active),
        ignored_rules=tuple(ignored),
        directives=directives,
        sources_by_key=sources_by_key,
        instructions=tuple(instructions),
    )


def estimate_tokens(text: str) -> int:
    if not text:
        return 0
    return max(1, math.ceil(len(text) / 4))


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
    _validate_non_empty(path, "path")
    if start_line < 1 or end_line < start_line:
        raise ValueError(f"invalid line range [{start_line}, {end_line}]")
    lines = text.splitlines()
    if not lines:
        raise ValueError("cannot slice an empty file")
    if start_line > len(lines):
        raise ValueError(
            f"start_line {start_line} exceeds file line count {len(lines)}"
        )
    clamped_end = min(end_line, len(lines))
    content = "\n".join(lines[start_line - 1 : clamped_end])
    return CodeSlice(
        path=path,
        start_line=start_line,
        end_line=clamped_end,
        content=content,
        pinned=pinned,
        modified=modified,
        opened=opened,
    )


def _is_redundant(candidate: CodeSlice, chosen: list[CodeSlice]) -> bool:
    cand_path = _normalize_path(candidate.path)
    cand_body = candidate.content.strip()
    for prev in chosen:
        if _normalize_path(prev.path) != cand_path:
            continue
        if max(candidate.start_line, prev.start_line) <= min(
            candidate.end_line, prev.end_line
        ):
            return True
        if cand_body and cand_body == prev.content.strip():
            return True
    return False


def pack_context(
    candidates: list[CodeSlice] | tuple[CodeSlice, ...],
    query: str,
    *,
    max_tokens: int,
    active_paths: list[str] | tuple[str, ...] = (),
) -> ContextPack:
    if max_tokens <= 0:
        raise ValueError("max_tokens must be positive")

    query_terms = _tokenize(query)
    active_set = {_normalize_path(p) for p in active_paths if p.strip()}

    scored: list[ScoredSlice] = []
    for item in candidates:
        slice_terms = _tokenize(f"{item.path}\n{item.content}")
        matched = tuple(sorted(query_terms & slice_terms))
        norm_path = _normalize_path(item.path)
        score = (
            (100.0 if item.pinned else 0.0)
            + (15.0 if item.modified else 0.0)
            + (5.0 if item.opened else 0.0)
            + (10.0 if norm_path in active_set else 0.0)
            + 3.0 * len(matched)
        )
        est = estimate_tokens(item.content)
        scored.append(
            ScoredSlice(
                slice=item,
                score=score,
                estimated_tokens=est,
                matched_terms=matched,
            )
        )

    scored.sort(
        key=lambda sc: (
            -sc.score,
            sc.estimated_tokens,
            _normalize_path(sc.slice.path),
            sc.slice.start_line,
            sc.slice.end_line,
        )
    )

    selected: list[ScoredSlice] = []
    dropped: list[ScoredSlice] = []
    chosen_slices: list[CodeSlice] = []
    total_tokens = 0
    pinned_overflow = False

    for item in scored:
        if _is_redundant(item.slice, chosen_slices):
            dropped.append(item)
            continue
        if total_tokens + item.estimated_tokens <= max_tokens:
            selected.append(item)
            chosen_slices.append(item.slice)
            total_tokens += item.estimated_tokens
        else:
            dropped.append(item)
            if item.slice.pinned:
                pinned_overflow = True

    return ContextPack(
        selected=tuple(selected),
        dropped=tuple(dropped),
        total_tokens=total_tokens,
        max_tokens=max_tokens,
        pinned_overflow=pinned_overflow,
    )


def audit_task_spec(spec: TaskSpec) -> TaskAuditReport:
    prompt_stripped = spec.prompt.strip()
    words = re.findall(r"[a-z0-9_]+", prompt_stripped.lower())
    word_set = set(words)

    issues: list[str] = []
    suggestions: list[str] = []

    has_scope = bool(spec.target_paths) or bool(_PATH_HINT_RE.search(prompt_stripped))
    if not has_scope:
        issues.append("missing-scope")
        suggestions.append("Specify concrete target_paths or file/symbol names.")

    has_checks = bool(spec.acceptance_checks) or bool(word_set & _VERIFY_KEYWORDS)
    if not has_checks:
        issues.append("missing-acceptance-check")
        suggestions.append("Add verifiable acceptance_checks or a test command.")

    if not spec.constraints:
        issues.append("missing-constraints")
        suggestions.append("State explicit constraints (e.g., stdlib-only, API invariants).")

    is_vague = len(words) < 6 or (
        bool(word_set & _VAGUE_WORDS)
        and (not spec.target_paths or not spec.acceptance_checks)
    )
    if is_vague:
        issues.append("vague-prompt")
        suggestions.append("Replace generic verbs with concrete behavior and target scope.")

    if not spec.target_paths and bool(word_set & _PRONOUN_WORDS):
        issues.append("ambiguous-pronoun-reference")
        suggestions.append("Resolve dangling pronouns ('this'/'it') to explicit files or symbols.")

    score = max(0, 100 - 25 * len(issues))
    if not issues:
        quality = "ready"
    elif len(issues) == 1:
        quality = "needs-clarification"
    else:
        quality = "ambiguous"

    return TaskAuditReport(
        spec_quality=quality,
        issues=tuple(issues),
        suggestions=tuple(suggestions),
        score=score,
        passed=not issues,
    )
