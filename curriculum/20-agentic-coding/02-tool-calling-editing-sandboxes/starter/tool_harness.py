"""Lesson 20-02: tool calling, structured editing & safe sandboxes (starter).

Implement validate_tool_call, is_sensitive_path, resolve_workspace_path,
apply_structured_edits, classify_shell_command, and ToolHarness per README section 2.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path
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


def validate_tool_call(
    call: ToolCall, schemas: dict[str, ToolSchema]
) -> ValidationResult:
    raise NotImplementedError("TODO: implement validate_tool_call")


def is_sensitive_path(rel_path: str) -> bool:
    raise NotImplementedError("TODO: implement is_sensitive_path")


def resolve_workspace_path(
    workspace_root: Path | str,
    requested_path: str,
    *,
    allow_sensitive: bool = False,
) -> Path:
    raise NotImplementedError("TODO: implement resolve_workspace_path")


def apply_structured_edits(
    workspace_root: Path | str,
    requested_path: str,
    edits: list[EditHunk] | tuple[EditHunk, ...],
    *,
    allow_multiple_matches: bool = False,
) -> EditResult:
    raise NotImplementedError("TODO: implement apply_structured_edits")


def classify_shell_command(command: str) -> CommandAssessment:
    raise NotImplementedError("TODO: implement classify_shell_command")


class ToolHarness:
    def __init__(
        self,
        workspace_root: Path | str,
        schemas: dict[str, ToolSchema] | None = None,
        *,
        command_runner: Callable[[str, Path], str] | None = None,
    ) -> None:
        raise NotImplementedError("TODO: implement ToolHarness.__init__")

    def transcript(self) -> tuple[TranscriptEntry, ...]:
        raise NotImplementedError("TODO: implement ToolHarness.transcript")

    def execute_call(
        self, call: ToolCall, *, approved: bool = False
    ) -> TranscriptEntry:
        raise NotImplementedError("TODO: implement ToolHarness.execute_call")
