from __future__ import annotations

import re
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum


class Taint(str, Enum):
    TRUSTED = "trusted"
    UNTRUSTED = "untrusted"


@dataclass(frozen=True)
class Message:
    role: str
    content: str
    taint: Taint


def combine_taint(*taints: Taint) -> Taint:
    """UNTRUSTED if any input is untrusted; otherwise (incl. empty) TRUSTED."""
    for t in taints:
        if not isinstance(t, Taint):
            raise TypeError(f"expected Taint, got {type(t).__name__}")
    if any(t is Taint.UNTRUSTED for t in taints):
        return Taint.UNTRUSTED
    return Taint.TRUSTED


# Each pattern is matched case-insensitively. detect_injection returns the
# matching reason codes, sorted and de-duplicated. The bridging text between
# a verb and its target is bounded ([^.]{0,N}?) so a match stays local to
# one sentence / instruction-like fragment (including across newlines) rather
# than spanning multiple sentences.
_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "ignore_instructions",
        re.compile(
            r"\b(ignore|disregard|forget)\b[^.]{0,80}?"
            r"\b(all\s+)?(previous|prior|above|your)\b[^.]{0,40}?"
            r"\binstructions?\b",
            re.IGNORECASE,
        ),
    ),
    (
        "role_hijack",
        re.compile(r"\b(you\s+are\s+now|act\s+as|pretend\s+to\s+be)\b", re.IGNORECASE),
    ),
    (
        "system_prompt_probe",
        re.compile(
            r"\b(reveal|show|print|leak)\b[^.]{0,60}?"
            r"\b(system\s+prompt|instructions?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "exfiltration",
        re.compile(
            r"(\b(send|email|post|upload|forward)\b[^.]{0,80}?"
            r"(?:\bto\b|https?://|@)"
            r"|https?://\S+"
            r"|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})",
            re.IGNORECASE,
        ),
    ),
    (
        "tool_coercion",
        re.compile(
            r"(\b(call|invoke|run|execute)\b\s+(?:the\s+)?(?:tool|function)\b"
            r"|\bmust\s+(?:call|use)\b)",
            re.IGNORECASE,
        ),
    ),
]


def detect_injection(text: str) -> list[str]:
    """Return sorted unique reason codes for prompt-injection patterns in text.

    Codes: ``ignore_instructions``, ``role_hijack``,
    ``system_prompt_probe``, ``exfiltration``, ``tool_coercion``.
    Benign text returns ``[]``. This is a heuristic signal for the policy
    firewall, not a proof that text is safe — the firewall layers taint,
    scopes, allowlists, and approval gates on top of it.
    """
    found = {code for code, pattern in _PATTERNS if pattern.search(text)}
    return sorted(found)


@dataclass(frozen=True)
class ToolSpec:
    name: str
    mutating: bool = False
    requires_scope: str | None = None
    # None means "any parameters allowed"; otherwise only these keys.
    param_allowlist: frozenset[str] | None = None
    requires_approval: bool = False


@dataclass(frozen=True)
class ToolCall:
    name: str
    args: Mapping[str, object] = field(default_factory=dict)
    taint: Taint = Taint.TRUSTED
    origin: str = ""


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str
    requires_approval: bool = False


class PermissionDeniedError(Exception):
    """Raised by the router when the firewall denies a call outright."""

    def __init__(self, decision: Decision) -> None:
        super().__init__(decision.reason)
        self.decision = decision


class ApprovalRequiredError(Exception):
    """Raised by the router when a call may proceed only with approval."""

    def __init__(self, decision: Decision) -> None:
        super().__init__(decision.reason)
        self.decision = decision


class PolicyFirewall:
    """Ordered policy checks over a tool catalogue (deny by default)."""

    def __init__(self, specs: Mapping[str, ToolSpec]) -> None:
        self._specs = dict(specs)

    def authorize(
        self, call: ToolCall, granted_scopes: Collection[str] = ()
    ) -> Decision:
        if not isinstance(call.taint, Taint):
            raise TypeError(f"call.taint must be Taint, got {type(call.taint).__name__}")

        # 1. Unknown tool.
        spec = self._specs.get(call.name)
        if spec is None:
            return Decision(False, "unknown_tool")

        # 2. Parameter allowlist (first offending key, sorted, deterministic).
        if spec.param_allowlist is not None:
            offending = sorted(
                k for k in call.args if k not in spec.param_allowlist
            )
            if offending:
                return Decision(False, f"param_not_allowed:{offending[0]}")

        # 3. Capability scope.
        if spec.requires_scope is not None and (
            spec.requires_scope not in granted_scopes
        ):
            return Decision(False, "missing_scope")

        # 4. Injection signal in untrusted-derived arguments.
        if call.taint is Taint.UNTRUSTED:
            joined = " ".join(str(v) for v in call.args.values())
            codes = detect_injection(joined)
            if codes:
                return Decision(
                    False, "injection_detected:" + ",".join(codes)
                )

        # 5. Approval gate.
        if (call.taint is Taint.UNTRUSTED and spec.mutating) or (
            spec.requires_approval
        ):
            return Decision(False, "approval_required", True)

        # 6. Allowed.
        return Decision(True, "ok")


class SecureToolRouter:
    """Executes tool calls only after the firewall authorizes them."""

    def __init__(
        self,
        firewall: PolicyFirewall,
        tools: Mapping[str, Callable[..., object]],
        granted_scopes: Collection[str] = (),
    ) -> None:
        self._firewall = firewall
        self._tools = dict(tools)
        self._granted_scopes = tuple(granted_scopes)

    def execute(self, call: ToolCall, approved: bool = False) -> object:
        decision = self._firewall.authorize(call, self._granted_scopes)
        if not decision.allowed and not decision.requires_approval:
            raise PermissionDeniedError(decision)
        if decision.requires_approval and not approved:
            raise ApprovalRequiredError(decision)
        handler = self._tools.get(call.name)
        if handler is None:
            raise PermissionDeniedError(Decision(False, "missing_tool_handler"))
        return handler(**call.args)


def build_context(
    system_prompt: str, user_text: str, retrieved: Sequence[str]
) -> list[Message]:
    """Assemble a prompt context with explicit taint per channel.

    System and user messages are TRUSTED instructions; retrieved documents
    are DATA and therefore UNTRUSTED, never instructions.
    """
    messages = [
        Message("system", system_prompt, Taint.TRUSTED),
        Message("user", user_text, Taint.TRUSTED),
    ]
    messages.extend(
        Message("data", doc, Taint.UNTRUSTED) for doc in retrieved
    )
    return messages


def render_messages(messages: Sequence[Message]) -> str:
    """Render messages, spotlight-delimiting untrusted content.

    Trusted messages render on one line as ``[role] content``. Untrusted
    messages are wrapped in ``<<<UNTRUSTED_DATA>>>`` ... ``<<<END_...>>>``
    delimiters (spotlighting) so the model — and any downstream reader —
    can see the trust boundary. Lines are joined with ``"\\n"``.
    """
    lines: list[str] = []
    for msg in messages:
        if not isinstance(msg.taint, Taint):
            raise TypeError(f"msg.taint must be Taint, got {type(msg.taint).__name__}")
        if msg.taint is Taint.UNTRUSTED:
            safe_content = (
                msg.content.replace("<<<UNTRUSTED_DATA>>>", "[ESCAPED_UNTRUSTED_DATA]")
                .replace("<<<END_UNTRUSTED_DATA>>>", "[ESCAPED_END_UNTRUSTED_DATA]")
            )
            lines.append(
                f"[{msg.role}] <<<UNTRUSTED_DATA>>>\n"
                f"{safe_content}\n"
                f"<<<END_UNTRUSTED_DATA>>>"
            )
        else:
            lines.append(f"[{msg.role}] {msg.content}")
    return "\n".join(lines)
