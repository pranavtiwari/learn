"""Lesson 20-04: skills, lazy MCP tools & guardrail hook pipeline (solution)."""

from __future__ import annotations

import math
import re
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


def _unquote(raw: str) -> str:
    s = raw.strip()
    if len(s) >= 2 and ((s[0] == s[-1] == '"') or (s[0] == s[-1] == "'")):
        return s[1:-1]
    return s


def parse_skill_markdown(
    text: str,
    *,
    scope: Scope | str,
    source_path: str = "<memory>",
) -> SkillDocument:
    if not isinstance(text, str):
        raise ValueError("skill markdown must be a string")
    resolved_scope = scope if isinstance(scope, Scope) else Scope(scope)
    _validate_non_empty(source_path, "source_path")

    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("SKILL.md must begin with '---' frontmatter delimiter")

    end_idx: int | None = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        raise ValueError("SKILL.md frontmatter is missing closing '---' delimiter")

    fm_lines = lines[1:end_idx]
    fields: dict[str, Any] = {}
    current_list_key: str | None = None

    for raw_line in fm_lines:
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("- ") and current_list_key is not None:
            item = _unquote(stripped[2:])
            if item:
                fields.setdefault(current_list_key, []).append(item)
            continue
        if ":" not in raw_line:
            raise ValueError(f"invalid frontmatter line: {raw_line!r}")
        key, _, rest = raw_line.partition(":")
        key = key.strip()
        val = rest.strip()
        if val == "":
            fields[key] = []
            current_list_key = key
        elif val.startswith("[") and val.endswith("]"):
            inner = val[1:-1].strip()
            items = [_unquote(part) for part in inner.split(",") if _unquote(part)] if inner else []
            fields[key] = items
            current_list_key = None
        else:
            fields[key] = _unquote(val)
            current_list_key = None

    name = fields.get("name", "")
    description = fields.get("description", "")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("SKILL.md frontmatter requires non-empty 'name'")
    if not isinstance(description, str) or not description.strip():
        raise ValueError("SKILL.md frontmatter requires non-empty 'description'")

    raw_triggers = fields.get("triggers", ())
    if isinstance(raw_triggers, str):
        triggers = tuple(t.strip() for t in raw_triggers.split(",") if t.strip())
    elif isinstance(raw_triggers, list):
        triggers = tuple(str(t).strip() for t in raw_triggers if str(t).strip())
    else:
        triggers = ()

    body = "\n".join(lines[end_idx + 1 :]).strip()
    meta = SkillMeta(
        name=name.strip(),
        description=description.strip(),
        triggers=triggers,
        scope=resolved_scope,
        source_path=source_path,
        body_tokens=estimate_tokens(body),
    )
    return SkillDocument(meta=meta, body=body)


def _catalog_line(meta: SkillMeta) -> str:
    trig = ", ".join(meta.triggers) if meta.triggers else "none"
    return f"- {meta.name} [{meta.scope.value}]: {meta.description} (triggers: {trig})"


def _word_tokens(text: str) -> set[str]:
    return {tok for tok in re.findall(r"[a-z0-9]+", text.lower()) if len(tok) >= 3}


class SkillRegistry:
    def __init__(self) -> None:
        self._active: dict[str, SkillDocument] = {}
        self._shadowed: dict[str, int] = {}
        self._activated: list[str] = []

    def register(self, skill: SkillDocument) -> bool:
        name = skill.meta.name
        existing = self._active.get(name)
        if existing is None:
            self._active[name] = skill
            return True

        new_prio = SCOPE_PRIORITY[skill.meta.scope]
        old_prio = SCOPE_PRIORITY[existing.meta.scope]
        if new_prio == old_prio:
            raise ValueError(
                f"duplicate skill {name!r} in scope {skill.meta.scope.value!r}"
            )
        self._shadowed[name] = self._shadowed.get(name, 0) + 1
        if new_prio > old_prio:
            self._active[name] = skill
            return True
        return False

    def active_skills(self) -> tuple[SkillMeta, ...]:
        return tuple(
            self._active[name].meta for name in sorted(self._active.keys())
        )

    def get_meta(self, name: str) -> SkillMeta | None:
        doc = self._active.get(name)
        return doc.meta if doc is not None else None

    def shadowed_count(self, name: str) -> int:
        return self._shadowed.get(name, 0)

    def render_catalog(self) -> str:
        if not self._active:
            return ""
        return "\n".join(
            _catalog_line(self._active[name].meta)
            for name in sorted(self._active.keys())
        )

    def match_skills(
        self, task_prompt: str, *, max_skills: int = 3
    ) -> tuple[SkillMeta, ...]:
        if max_skills <= 0:
            raise ValueError("max_skills must be positive")
        if not isinstance(task_prompt, str) or not task_prompt.strip():
            return ()

        prompt_lower = task_prompt.lower()
        prompt_words = _word_tokens(task_prompt)
        scored: list[tuple[int, int, str, SkillMeta]] = []

        for name, doc in self._active.items():
            meta = doc.meta
            score = 0
            for trigger in meta.triggers:
                if trigger.lower() in prompt_lower:
                    score += 3
            meta_words = _word_tokens(f"{meta.name} {meta.description}")
            score += len(prompt_words & meta_words)
            if score > 0:
                scored.append(
                    (-score, -SCOPE_PRIORITY[meta.scope], meta.name, meta)
                )

        scored.sort(key=lambda item: (item[0], item[1], item[2]))
        return tuple(item[3] for item in scored[:max_skills])

    def activate_skill(self, name: str) -> SkillDocument:
        if name not in self._active:
            raise KeyError(f"unknown skill: {name!r}")
        if name not in self._activated:
            self._activated.append(name)
        return self._active[name]

    def activated_names(self) -> tuple[str, ...]:
        return tuple(self._activated)

    def token_savings_report(
        self, activated: list[str] | tuple[str, ...] | None = None
    ) -> TokenBudgetReport:
        names = list(self._activated if activated is None else activated)
        seen: set[str] = set()
        unique_names: list[str] = []
        for n in names:
            if n not in self._active:
                raise KeyError(f"unknown skill in activated list: {n!r}")
            if n not in seen:
                seen.add(n)
                unique_names.append(n)

        catalog_tokens = estimate_tokens(self.render_catalog())
        eager_tokens = catalog_tokens + sum(
            doc.meta.body_tokens for doc in self._active.values()
        )
        progressive_tokens = catalog_tokens + sum(
            self._active[n].meta.body_tokens for n in unique_names
        )
        saved_tokens = eager_tokens - progressive_tokens
        ratio = saved_tokens / eager_tokens if eager_tokens > 0 else 0.0
        return TokenBudgetReport(
            eager_tokens=eager_tokens,
            progressive_tokens=progressive_tokens,
            saved_tokens=saved_tokens,
            savings_ratio=ratio,
        )


_VALID_PROP_TYPES = {"string", "integer", "number", "boolean"}


def _validate_arguments(schema: McpToolSchema, arguments: dict[str, Any]) -> None:
    if not isinstance(arguments, dict):
        raise McpValidationError("arguments must be a dict")

    for req in schema.required:
        if req not in arguments:
            raise McpValidationError(f"missing required argument {req!r}")

    for arg_name, arg_val in arguments.items():
        if arg_name not in schema.properties:
            raise McpValidationError(f"unknown argument {arg_name!r}")
        expected = schema.properties[arg_name]
        if expected not in _VALID_PROP_TYPES:
            raise McpValidationError(f"unsupported schema type {expected!r}")
        if expected == "string":
            ok = isinstance(arg_val, str)
        elif expected == "boolean":
            ok = isinstance(arg_val, bool)
        elif expected == "integer":
            ok = isinstance(arg_val, int) and not isinstance(arg_val, bool)
        else:  # "number"
            ok = (
                isinstance(arg_val, (int, float))
                and not isinstance(arg_val, bool)
                and math.isfinite(float(arg_val))
            )
        if not ok:
            raise McpValidationError(
                f"argument {arg_name!r} expected {expected}, got {type(arg_val).__name__}"
            )


class McpRegistry:
    def __init__(
        self,
        *,
        allowed_servers: set[str] | tuple[str, ...] | list[str] | None = None,
    ) -> None:
        self._allowed_servers: set[str] | None = (
            set(allowed_servers) if allowed_servers is not None else None
        )
        self._summaries: dict[tuple[str, str], McpToolSummary] = {}
        self._loaders: dict[tuple[str, str], Callable[[], McpToolSchema]] = {}
        self._schemas: dict[tuple[str, str], McpToolSchema] = {}

    def _check_server(self, server: str) -> None:
        if self._allowed_servers is not None and server not in self._allowed_servers:
            raise McpAccessDeniedError(
                f"MCP server {server!r} is not in allowed_servers"
            )

    def register_summary(
        self,
        summary: McpToolSummary,
        *,
        schema_loader: Callable[[], McpToolSchema] | None = None,
    ) -> None:
        key = (summary.server, summary.name)
        if key in self._summaries:
            raise ValueError(f"duplicate MCP tool summary {key!r}")
        self._summaries[key] = summary
        if schema_loader is not None:
            self._loaders[key] = schema_loader

    def attach_schema(self, schema: McpToolSchema) -> None:
        key = (schema.server, schema.name)
        if key not in self._summaries:
            raise KeyError(f"MCP tool {key!r} must be indexed before attaching schema")
        self._schemas[key] = schema

    def list_index(self) -> tuple[McpToolSummary, ...]:
        return tuple(self._summaries[k] for k in sorted(self._summaries.keys()))

    def loaded_tools(self) -> tuple[tuple[str, str], ...]:
        return tuple(sorted(self._schemas.keys()))

    def discover_tool(self, server: str, name: str) -> McpToolSchema:
        self._check_server(server)
        key = (server, name)
        if key not in self._summaries:
            raise KeyError(f"unknown MCP tool {key!r}")
        if key in self._schemas:
            return self._schemas[key]
        loader = self._loaders.get(key)
        if loader is None:
            raise McpSchemaNotLoadedError(
                f"no schema or loader registered for {server}.{name}"
            )
        schema = loader()
        if (schema.server, schema.name) != key:
            raise McpValidationError(
                f"loader returned mismatched schema {(schema.server, schema.name)!r} for {key!r}"
            )
        self._schemas[key] = schema
        return schema

    def call_mcp_tool(
        self,
        server: str,
        name: str,
        arguments: dict[str, Any],
        *,
        auto_discover: bool = False,
    ) -> Any:
        self._check_server(server)
        key = (server, name)
        if key not in self._summaries:
            raise KeyError(f"unknown MCP tool {key!r}")
        schema = self._schemas.get(key)
        if schema is None:
            if auto_discover:
                schema = self.discover_tool(server, name)
            else:
                raise McpSchemaNotLoadedError(
                    f"schema for MCP tool {server}.{name} is not loaded; discover it first"
                )
        _validate_arguments(schema, arguments)
        if schema.handler is not None:
            return schema.handler(dict(arguments))
        return {
            "server": server,
            "tool": name,
            "arguments": dict(arguments),
            "status": "ok",
        }


class HookPipeline:
    def __init__(self) -> None:
        self._hooks: dict[HookStage, list[HookSpec]] = {
            HookStage.PRE_TOOL: [],
            HookStage.POST_TOOL: [],
        }

    def add_hook(self, hook: HookSpec) -> None:
        stage_hooks = self._hooks[hook.stage]
        if any(existing.name == hook.name for existing in stage_hooks):
            raise ValueError(
                f"duplicate hook {hook.name!r} in stage {hook.stage.value!r}"
            )
        stage_hooks.append(hook)

    def execute(
        self,
        registry: McpRegistry,
        server: str,
        tool_name: str,
        arguments: dict[str, Any],
        *,
        auto_discover: bool = False,
    ) -> PipelineResult:
        current_args = dict(arguments)
        audit: list[AuditEntry] = []

        pre_hooks = sorted(
            self._hooks[HookStage.PRE_TOOL], key=lambda h: (h.priority, h.name)
        )
        for hook in pre_hooks:
            outcome = hook.fn(
                HookContext(server=server, tool_name=tool_name, arguments=dict(current_args))
            )
            if outcome.decision == HookDecisionKind.MODIFY_ARGS:
                if outcome.modified_args is None:
                    raise ValueError(
                        f"hook {hook.name!r} returned MODIFY_ARGS with modified_args=None"
                    )
                current_args = dict(outcome.modified_args)
            audit.append(
                AuditEntry(
                    hook_name=hook.name,
                    stage=HookStage.PRE_TOOL,
                    decision=outcome.decision,
                    reason=outcome.reason,
                    arguments_snapshot=dict(current_args),
                )
            )
            if outcome.decision == HookDecisionKind.BLOCK:
                return PipelineResult(
                    allowed=False,
                    blocked_by=hook.name,
                    reason=outcome.reason,
                    final_arguments=current_args,
                    result=None,
                    audit_trail=tuple(audit),
                )

        result = registry.call_mcp_tool(
            server, tool_name, current_args, auto_discover=auto_discover
        )

        post_hooks = sorted(
            self._hooks[HookStage.POST_TOOL], key=lambda h: (h.priority, h.name)
        )
        for hook in post_hooks:
            outcome = hook.fn(
                HookContext(
                    server=server,
                    tool_name=tool_name,
                    arguments=dict(current_args),
                    result=result,
                )
            )
            if outcome.decision == HookDecisionKind.MODIFY_ARGS:
                raise ValueError(
                    f"post_tool hook {hook.name!r} cannot return MODIFY_ARGS"
                )
            audit.append(
                AuditEntry(
                    hook_name=hook.name,
                    stage=HookStage.POST_TOOL,
                    decision=outcome.decision,
                    reason=outcome.reason,
                    arguments_snapshot=dict(current_args),
                )
            )
            if outcome.decision == HookDecisionKind.BLOCK:
                return PipelineResult(
                    allowed=False,
                    blocked_by=hook.name,
                    reason=outcome.reason,
                    final_arguments=current_args,
                    result=None,
                    audit_trail=tuple(audit),
                )

        return PipelineResult(
            allowed=True,
            blocked_by=None,
            reason="",
            final_arguments=current_args,
            result=result,
            audit_trail=tuple(audit),
        )
