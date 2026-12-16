"""Lesson 20-04: skills, lazy MCP tools & guardrail hook pipeline (starter).

Implement parse_skill_markdown, SkillRegistry, McpRegistry, and HookPipeline
per README section 2. Dataclasses, enums, exceptions, and estimate_tokens are
provided.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable


class Scope(str, Enum):
    BUILTIN = "builtin"
    PLUGIN = "plugin"
    USER = "user"
    WORKSPACE = "workspace"


SCOPE_PRIORITY: dict[Scope, int] = {
    Scope.BUILTIN: 0,
    Scope.PLUGIN: 1,
    Scope.USER: 2,
    Scope.WORKSPACE: 3,
}


class HookStage(str, Enum):
    PRE_TOOL = "pre_tool"
    POST_TOOL = "post_tool"


class HookDecisionKind(str, Enum):
    ALLOW = "allow"
    MODIFY_ARGS = "modify_args"
    BLOCK = "block"


class McpAccessDeniedError(PermissionError):
    """Raised when an MCP tool call targets a server outside the allowlist."""


class McpSchemaNotLoadedError(RuntimeError):
    """Raised when calling an MCP tool before its full schema is loaded."""


class McpValidationError(ValueError):
    """Raised when MCP tool arguments or schemas fail contract validation."""


def estimate_tokens(text: str) -> int:
    """Deterministic char-based token estimate (~4 chars/token)."""
    if not text:
        return 0
    return (len(text) + 3) // 4


def _validate_non_empty(value: str, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    return value


@dataclass(frozen=True)
class SkillMeta:
    name: str
    description: str
    triggers: tuple[str, ...]
    scope: Scope
    source_path: str
    body_tokens: int


@dataclass(frozen=True)
class SkillDocument:
    meta: SkillMeta
    body: str


@dataclass(frozen=True)
class TokenBudgetReport:
    eager_tokens: int
    progressive_tokens: int
    saved_tokens: int
    savings_ratio: float


@dataclass(frozen=True)
class McpToolSummary:
    server: str
    name: str
    summary: str

    def __post_init__(self) -> None:
        _validate_non_empty(self.server, "server")
        _validate_non_empty(self.name, "tool name")
        _validate_non_empty(self.summary, "summary")


@dataclass(frozen=True)
class McpToolSchema:
    server: str
    name: str
    description: str
    properties: dict[str, str]
    required: tuple[str, ...] = ()
    handler: Callable[[dict[str, Any]], Any] | None = None

    def __post_init__(self) -> None:
        _validate_non_empty(self.server, "server")
        _validate_non_empty(self.name, "tool name")
        object.__setattr__(self, "properties", dict(self.properties))
        object.__setattr__(self, "required", tuple(self.required))


@dataclass(frozen=True)
class HookOutcome:
    decision: HookDecisionKind
    modified_args: dict[str, Any] | None = None
    reason: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.decision, HookDecisionKind):
            object.__setattr__(self, "decision", HookDecisionKind(self.decision))
        if self.modified_args is not None:
            object.__setattr__(self, "modified_args", dict(self.modified_args))


@dataclass(frozen=True)
class HookContext:
    server: str
    tool_name: str
    arguments: dict[str, Any]
    result: Any = None


@dataclass(frozen=True)
class HookSpec:
    name: str
    stage: HookStage
    priority: int
    fn: Callable[[HookContext], HookOutcome]

    def __post_init__(self) -> None:
        _validate_non_empty(self.name, "hook name")
        if not isinstance(self.stage, HookStage):
            object.__setattr__(self, "stage", HookStage(self.stage))


@dataclass(frozen=True)
class AuditEntry:
    hook_name: str
    stage: HookStage
    decision: HookDecisionKind
    reason: str
    arguments_snapshot: dict[str, Any]


@dataclass(frozen=True)
class PipelineResult:
    allowed: bool
    blocked_by: str | None
    reason: str
    final_arguments: dict[str, Any]
    result: Any
    audit_trail: tuple[AuditEntry, ...]


def parse_skill_markdown(
    text: str,
    *,
    scope: Scope | str,
    source_path: str = "<memory>",
) -> SkillDocument:
    raise NotImplementedError("TODO: implement parse_skill_markdown")


class SkillRegistry:
    def __init__(self) -> None:
        raise NotImplementedError("TODO: implement SkillRegistry.__init__")

    def register(self, skill: SkillDocument) -> bool:
        raise NotImplementedError("TODO: implement SkillRegistry.register")

    def active_skills(self) -> tuple[SkillMeta, ...]:
        raise NotImplementedError("TODO: implement SkillRegistry.active_skills")

    def get_meta(self, name: str) -> SkillMeta | None:
        raise NotImplementedError("TODO: implement SkillRegistry.get_meta")

    def shadowed_count(self, name: str) -> int:
        raise NotImplementedError("TODO: implement SkillRegistry.shadowed_count")

    def render_catalog(self) -> str:
        raise NotImplementedError("TODO: implement SkillRegistry.render_catalog")

    def match_skills(
        self, task_prompt: str, *, max_skills: int = 3
    ) -> tuple[SkillMeta, ...]:
        raise NotImplementedError("TODO: implement SkillRegistry.match_skills")

    def activate_skill(self, name: str) -> SkillDocument:
        raise NotImplementedError("TODO: implement SkillRegistry.activate_skill")

    def activated_names(self) -> tuple[str, ...]:
        raise NotImplementedError("TODO: implement SkillRegistry.activated_names")

    def token_savings_report(
        self, activated: list[str] | tuple[str, ...] | None = None
    ) -> TokenBudgetReport:
        raise NotImplementedError("TODO: implement SkillRegistry.token_savings_report")


class McpRegistry:
    def __init__(
        self,
        *,
        allowed_servers: set[str] | tuple[str, ...] | list[str] | None = None,
    ) -> None:
        raise NotImplementedError("TODO: implement McpRegistry.__init__")

    def register_summary(
        self,
        summary: McpToolSummary,
        *,
        schema_loader: Callable[[], McpToolSchema] | None = None,
    ) -> None:
        raise NotImplementedError("TODO: implement McpRegistry.register_summary")

    def attach_schema(self, schema: McpToolSchema) -> None:
        raise NotImplementedError("TODO: implement McpRegistry.attach_schema")

    def list_index(self) -> tuple[McpToolSummary, ...]:
        raise NotImplementedError("TODO: implement McpRegistry.list_index")

    def loaded_tools(self) -> tuple[tuple[str, str], ...]:
        raise NotImplementedError("TODO: implement McpRegistry.loaded_tools")

    def discover_tool(self, server: str, name: str) -> McpToolSchema:
        raise NotImplementedError("TODO: implement McpRegistry.discover_tool")

    def call_mcp_tool(
        self,
        server: str,
        name: str,
        arguments: dict[str, Any],
        *,
        auto_discover: bool = False,
    ) -> Any:
        raise NotImplementedError("TODO: implement McpRegistry.call_mcp_tool")


class HookPipeline:
    def __init__(self) -> None:
        raise NotImplementedError("TODO: implement HookPipeline.__init__")

    def add_hook(self, hook: HookSpec) -> None:
        raise NotImplementedError("TODO: implement HookPipeline.add_hook")

    def execute(
        self,
        registry: McpRegistry,
        server: str,
        tool_name: str,
        arguments: dict[str, Any],
        *,
        auto_discover: bool = False,
    ) -> PipelineResult:
        raise NotImplementedError("TODO: implement HookPipeline.execute")
