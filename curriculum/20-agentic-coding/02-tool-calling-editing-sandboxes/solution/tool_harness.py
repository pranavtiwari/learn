"""Lesson 20-02: tool calling, structured editing & safe sandboxes (solution)."""

from __future__ import annotations

import fnmatch
import os
import re
import tempfile
from dataclasses import dataclass
from enum import Enum
from pathlib import Path, PurePosixPath
from typing import Any, Callable


class FieldType(str, Enum):
    STRING = "string"
    INTEGER = "integer"
    BOOLEAN = "boolean"
    LIST = "list"


class CommandRisk(str, Enum):
    ALLOW = "allow"
    REQUIRE_APPROVAL = "require_approval"
    DENY = "deny"


class SandboxViolationError(PermissionError):
    """Raised when a path escapes the workspace or touches a sensitive secret."""


class EditError(ValueError):
    """Raised when structured edits cannot be applied cleanly and atomically."""


SENSITIVE_PATH_PATTERNS: tuple[str, ...] = (
    ".env",
    ".env.*",
    ".git/config",
    ".git/credentials",
    "*.pem",
    "*.key",
    "id_rsa",
    "id_ed25519",
    "credentials.json",
    ".aws/credentials",
    ".npmrc",
    ".pypirc",
)

_DENY_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"\b(?:curl|wget)\b[^|]*\|\s*(?:sh|bash|zsh|python3?|perl)\b", re.I),
        "remote-pipe-to-shell",
    ),
    (
        re.compile(r"\brm\s+-[a-z]*[rf][a-z]*\s+(?:/\s*$|/\*|~(?:/|\s|$))", re.I),
        "destructive-root-or-home-rm",
    ),
    (re.compile(r"\b(?:mkfs(?:\.\w+)?|dd\s+.*\bof=/dev/)", re.I), "destructive-disk-op"),
    (
        re.compile(r"\b(?:sudo|su|nsenter|chroot)\b", re.I),
        "privilege-or-sandbox-bypass",
    ),
    (
        re.compile(r"\bchmod\s+777\s+/", re.I),
        "insecure-root-chmod",
    ),
    (
        re.compile(
            r"(?:\.env\b|id_rsa|id_ed25519|/etc/shadow|\.aws/credentials|AWS_SECRET)"
            r".*(?:\bcurl\b|\bwget\b|\bnc\b|\bscp\b|\bbase64\b)"
            r"|(?:\bcurl\b|\bwget\b|\bnc\b|\bscp\b).*(?:\.env\b|id_rsa|id_ed25519|/etc/shadow|AWS_SECRET)",
            re.I,
        ),
        "credential-exfiltration",
    ),
)

_APPROVAL_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?:^|\s)(?:rm|mv|chmod|chown|kill|pkill)\b", re.I), "filesystem-or-process-mutation"),
    (re.compile(r"\bgit\s+(?:push|reset\s+--hard|clean\s+-[a-z]*f)\b", re.I), "git-mutating-or-destructive"),
    (re.compile(r"\b(?:pip|pip3|npm|yarn|pnpm|brew|cargo)\s+install\b", re.I), "package-installation"),
    (re.compile(r"\b(?:curl|wget|ssh|scp)\b", re.I), "network-or-remote-transfer"),
    (re.compile(r">{1,2}\s*\S+", re.I), "shell-output-redirection"),
)


def _validate_non_empty(value: str, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value


@dataclass(frozen=True)
class FieldSchema:
    name: str
    field_type: FieldType
    required: bool = True
    non_empty: bool = False
    enum: tuple[str, ...] = ()
    min_value: int | None = None
    max_value: int | None = None

    def __post_init__(self) -> None:
        _validate_non_empty(self.name, "field name")
        if not isinstance(self.field_type, FieldType):
            object.__setattr__(self, "field_type", FieldType(self.field_type))
        object.__setattr__(self, "enum", tuple(self.enum))


@dataclass(frozen=True)
class ToolSchema:
    name: str
    fields: tuple[FieldSchema, ...] = ()
    allow_extra_fields: bool = False

    def __post_init__(self) -> None:
        _validate_non_empty(self.name, "tool name")
        object.__setattr__(self, "fields", tuple(self.fields))


@dataclass(frozen=True)
class ToolCall:
    tool_name: str
    arguments: dict[str, Any]

    def __post_init__(self) -> None:
        _validate_non_empty(self.tool_name, "tool_name")
        object.__setattr__(self, "arguments", dict(self.arguments))


@dataclass(frozen=True)
class ValidationErrorDetail:
    field: str
    code: str
    message: str


@dataclass(frozen=True)
class ValidationResult:
    valid: bool
    tool_name: str
    errors: tuple[ValidationErrorDetail, ...]


@dataclass(frozen=True)
class EditHunk:
    target: str
    replacement: str
    replace_all: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.target, str) or self.target == "":
            raise ValueError("EditHunk.target must be a non-empty string")
        if not isinstance(self.replacement, str):
            raise ValueError("EditHunk.replacement must be a string")


@dataclass(frozen=True)
class EditResult:
    path: str
    applied_hunks: int
    replacements_made: int
    original_text: str
    updated_text: str


@dataclass(frozen=True)
class CommandAssessment:
    command: str
    risk: CommandRisk
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class TranscriptEntry:
    seq: int
    tool_name: str
    arguments: dict[str, Any]
    decision: str
    detail: str


DEFAULT_TOOL_SCHEMAS: dict[str, ToolSchema] = {
    "read_file": ToolSchema(
        name="read_file",
        fields=(
            FieldSchema("path", FieldType.STRING, required=True, non_empty=True),
            FieldSchema("start_line", FieldType.INTEGER, required=False, min_value=1),
            FieldSchema("end_line", FieldType.INTEGER, required=False, min_value=1),
        ),
    ),
    "edit_file": ToolSchema(
        name="edit_file",
        fields=(
            FieldSchema("path", FieldType.STRING, required=True, non_empty=True),
            FieldSchema("edits", FieldType.LIST, required=True, non_empty=True),
        ),
    ),
    "run_command": ToolSchema(
        name="run_command",
        fields=(
            FieldSchema("command", FieldType.STRING, required=True, non_empty=True),
        ),
    ),
}


def _matches_type(value: Any, expected: FieldType) -> bool:
    if expected == FieldType.STRING:
        return isinstance(value, str)
    if expected == FieldType.INTEGER:
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == FieldType.BOOLEAN:
        return isinstance(value, bool)
    if expected == FieldType.LIST:
        return isinstance(value, list)
    return False


def validate_tool_call(
    call: ToolCall, schemas: dict[str, ToolSchema]
) -> ValidationResult:
    schema = schemas.get(call.tool_name)
    if schema is None:
        return ValidationResult(
            valid=False,
            tool_name=call.tool_name,
            errors=(
                ValidationErrorDetail(
                    field="__tool__",
                    code="unknown-tool",
                    message=f"unknown tool: {call.tool_name}",
                ),
            ),
        )

    errors: list[ValidationErrorDetail] = []
    known_fields = {f.name: f for f in schema.fields}

    for field_spec in schema.fields:
        if field_spec.name not in call.arguments:
            if field_spec.required:
                errors.append(
                    ValidationErrorDetail(
                        field=field_spec.name,
                        code="missing",
                        message=f"missing required field '{field_spec.name}'",
                    )
                )
            continue

        val = call.arguments[field_spec.name]
        if not _matches_type(val, field_spec.field_type):
            errors.append(
                ValidationErrorDetail(
                    field=field_spec.name,
                    code="type-mismatch",
                    message=f"expected {field_spec.field_type.value} for '{field_spec.name}'",
                )
            )
            continue

        if field_spec.non_empty:
            if field_spec.field_type == FieldType.STRING and not val.strip():
                errors.append(
                    ValidationErrorDetail(
                        field=field_spec.name,
                        code="empty",
                        message=f"field '{field_spec.name}' must be non-empty",
                    )
                )
            elif field_spec.field_type == FieldType.LIST and len(val) == 0:
                errors.append(
                    ValidationErrorDetail(
                        field=field_spec.name,
                        code="empty",
                        message=f"field '{field_spec.name}' must not be empty",
                    )
                )

        if field_spec.enum and val not in field_spec.enum:
            errors.append(
                ValidationErrorDetail(
                    field=field_spec.name,
                    code="enum",
                    message=f"value {val!r} not in allowed enum {field_spec.enum}",
                )
            )

        if field_spec.field_type == FieldType.INTEGER:
            if field_spec.min_value is not None and val < field_spec.min_value:
                errors.append(
                    ValidationErrorDetail(
                        field=field_spec.name,
                        code="range",
                        message=f"'{field_spec.name}' must be >= {field_spec.min_value}",
                    )
                )
            if field_spec.max_value is not None and val > field_spec.max_value:
                errors.append(
                    ValidationErrorDetail(
                        field=field_spec.name,
                        code="range",
                        message=f"'{field_spec.name}' must be <= {field_spec.max_value}",
                    )
                )

    if not schema.allow_extra_fields:
        for extra in sorted(k for k in call.arguments if k not in known_fields):
            errors.append(
                ValidationErrorDetail(
                    field=extra,
                    code="unknown-field",
                    message=f"unexpected argument '{extra}'",
                )
            )

    return ValidationResult(
        valid=not errors,
        tool_name=call.tool_name,
        errors=tuple(errors),
    )


def is_sensitive_path(rel_path: str) -> bool:
    norm = rel_path.replace("\\", "/").strip().lower()
    while norm.startswith("./"):
        norm = norm[2:]
    if not norm:
        return False
    basename = PurePosixPath(norm).name
    for pat in SENSITIVE_PATH_PATTERNS:
        pat_l = pat.lower()
        if "/" in pat_l:
            if fnmatch.fnmatchcase(norm, pat_l) or norm.endswith("/" + pat_l):
                return True
        else:
            if fnmatch.fnmatchcase(basename, pat_l) or fnmatch.fnmatchcase(norm, pat_l):
                return True
    return False


def resolve_workspace_path(
    workspace_root: Path | str,
    requested_path: str,
    *,
    allow_sensitive: bool = False,
) -> Path:
    _validate_non_empty(requested_path, "requested_path")
    if "\x00" in requested_path:
        raise SandboxViolationError("null byte in requested path")

    root = Path(workspace_root).resolve(strict=False)
    req = Path(requested_path)
    candidate = req if req.is_absolute() else root / req
    resolved = candidate.resolve(strict=False)

    try:
        rel = resolved.relative_to(root).as_posix()
    except ValueError as exc:
        raise SandboxViolationError(
            f"path '{requested_path}' escapes workspace root '{root}'"
        ) from exc

    if not allow_sensitive and is_sensitive_path(rel):
        raise SandboxViolationError(
            f"access to sensitive path '{rel}' is blocked"
        )
    return resolved


def apply_structured_edits(
    workspace_root: Path | str,
    requested_path: str,
    edits: list[EditHunk] | tuple[EditHunk, ...],
    *,
    allow_multiple_matches: bool = False,
) -> EditResult:
    if not edits:
        raise EditError("edits must be non-empty")

    target_file = resolve_workspace_path(workspace_root, requested_path)
    if not target_file.is_file():
        raise EditError(f"target file does not exist: {requested_path}")

    original = target_file.read_text(encoding="utf-8")

    # Phase 1: locate every target against original text before touching disk.
    spans: list[tuple[int, int, str, int]] = []
    for idx, hunk in enumerate(edits):
        matches: list[tuple[int, int]] = []
        pos = 0
        while True:
            found = original.find(hunk.target, pos)
            if found == -1:
                break
            matches.append((found, found + len(hunk.target)))
            pos = found + len(hunk.target)

        if not matches:
            raise EditError(f"edit[{idx}]: target not found")
        if len(matches) > 1 and not (hunk.replace_all or allow_multiple_matches):
            raise EditError(
                f"edit[{idx}]: target is ambiguous ({len(matches)} matches)"
            )
        for start, end in matches:
            spans.append((start, end, hunk.replacement, idx))

    # Phase 2: reject overlapping target spans atomically.
    spans.sort(key=lambda sp: (sp[0], sp[1]))
    for i in range(1, len(spans)):
        prev_start, prev_end, _, prev_idx = spans[i - 1]
        curr_start, _, _, curr_idx = spans[i]
        if prev_end > curr_start or (prev_start == curr_start and prev_end == spans[i][1]):
            raise EditError(
                f"overlapping edit targets between edit[{prev_idx}] and edit[{curr_idx}]"
            )

    # Phase 3: apply in one pass and replace atomically.
    parts: list[str] = []
    cursor = 0
    for start, end, replacement, _ in spans:
        parts.append(original[cursor:start])
        parts.append(replacement)
        cursor = end
    parts.append(original[cursor:])
    updated = "".join(parts)

    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=target_file.parent,
            delete=False,
        ) as tmp:
            tmp.write(updated)
            tmp.flush()
            tmp_path = tmp.name
        os.replace(tmp_path, target_file)
    except Exception:
        if tmp_path is not None and os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise

    return EditResult(
        path=target_file.relative_to(Path(workspace_root).resolve(strict=False)).as_posix(),
        applied_hunks=len(edits),
        replacements_made=len(spans),
        original_text=original,
        updated_text=updated,
    )


def classify_shell_command(command: str) -> CommandAssessment:
    _validate_non_empty(command, "command")
    reasons: list[str] = []
    highest = CommandRisk.ALLOW

    # Check whole command first (catches pipe-to-shell and cross-pipe exfiltration).
    for pattern, reason in _DENY_RULES:
        if pattern.search(command):
            highest = CommandRisk.DENY
            if reason not in reasons:
                reasons.append(reason)

    segments = [seg.strip() for seg in re.split(r"&&|\|\||;|\|", command) if seg.strip()]
    for seg in segments:
        for pattern, reason in _DENY_RULES:
            if pattern.search(seg):
                highest = CommandRisk.DENY
                if reason not in reasons:
                    reasons.append(reason)
        for pattern, reason in _APPROVAL_RULES:
            if pattern.search(seg):
                if highest != CommandRisk.DENY:
                    highest = CommandRisk.REQUIRE_APPROVAL
                if reason not in reasons:
                    reasons.append(reason)

    return CommandAssessment(
        command=command,
        risk=highest,
        reasons=tuple(reasons),
    )


class ToolHarness:
    def __init__(
        self,
        workspace_root: Path | str,
        schemas: dict[str, ToolSchema] | None = None,
        *,
        command_runner: Callable[[str, Path], str] | None = None,
    ) -> None:
        self._root = Path(workspace_root).resolve(strict=False)
        self._schemas = dict(DEFAULT_TOOL_SCHEMAS if schemas is None else schemas)
        self._command_runner = command_runner
        self._transcript: list[TranscriptEntry] = []

    def transcript(self) -> tuple[TranscriptEntry, ...]:
        return tuple(self._transcript)

    def _record(
        self, call: ToolCall, decision: str, detail: str
    ) -> TranscriptEntry:
        entry = TranscriptEntry(
            seq=len(self._transcript) + 1,
            tool_name=call.tool_name,
            arguments=dict(call.arguments),
            decision=decision,
            detail=detail,
        )
        self._transcript.append(entry)
        return entry

    def execute_call(
        self, call: ToolCall, *, approved: bool = False
    ) -> TranscriptEntry:
        validation = validate_tool_call(call, self._schemas)
        if not validation.valid:
            summary = "; ".join(f"{e.field}:{e.code}" for e in validation.errors)
            return self._record(call, "validation_error", summary)

        if call.tool_name == "read_file":
            try:
                resolved = resolve_workspace_path(self._root, call.arguments["path"])
                if not resolved.is_file():
                    return self._record(call, "edit_error", f"file not found: {call.arguments['path']}")
                text = resolved.read_text(encoding="utf-8")
                lines = text.splitlines()
                start = call.arguments.get("start_line", 1)
                end = call.arguments.get("end_line", len(lines) if lines else 1)
                snippet = "\n".join(lines[start - 1 : end])
                return self._record(call, "executed", snippet)
            except SandboxViolationError as exc:
                return self._record(call, "denied", str(exc))

        if call.tool_name == "edit_file":
            raw_edits = call.arguments["edits"]
            try:
                hunks: list[EditHunk] = []
                for item in raw_edits:
                    if isinstance(item, EditHunk):
                        hunks.append(item)
                    elif isinstance(item, dict) and "target" in item and "replacement" in item:
                        hunks.append(
                            EditHunk(
                                target=item["target"],
                                replacement=item["replacement"],
                                replace_all=bool(item.get("replace_all", False)),
                            )
                        )
                    else:
                        return self._record(
                            call, "validation_error", "each edit must specify target and replacement"
                        )
                res = apply_structured_edits(self._root, call.arguments["path"], hunks)
                return self._record(
                    call,
                    "executed",
                    f"applied {res.applied_hunks} hunks ({res.replacements_made} replacements)",
                )
            except SandboxViolationError as exc:
                return self._record(call, "denied", str(exc))
            except (EditError, ValueError) as exc:
                return self._record(call, "edit_error", str(exc))

        if call.tool_name == "run_command":
            cmd = call.arguments["command"]
            assessment = classify_shell_command(cmd)
            if assessment.risk == CommandRisk.DENY:
                return self._record(
                    call, "denied", ", ".join(assessment.reasons) or "denied"
                )
            if assessment.risk == CommandRisk.REQUIRE_APPROVAL and not approved:
                return self._record(
                    call,
                    "approval_required",
                    ", ".join(assessment.reasons) or "approval required",
                )
            output = (
                self._command_runner(cmd, self._root)
                if self._command_runner is not None
                else f"executed:{cmd}"
            )
            return self._record(call, "executed", output)

        return self._record(call, "executed", "custom-tool-executed")
