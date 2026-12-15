from __future__ import annotations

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
    raise NotImplementedError("TODO: implement combine_taint")


def detect_injection(text: str) -> list[str]:
    raise NotImplementedError("TODO: implement detect_injection")


@dataclass(frozen=True)
class ToolSpec:
    name: str
    mutating: bool = False
    requires_scope: str | None = None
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
    def __init__(self, decision: Decision) -> None:
        super().__init__(decision.reason)
        self.decision = decision


class ApprovalRequiredError(Exception):
    def __init__(self, decision: Decision) -> None:
        super().__init__(decision.reason)
        self.decision = decision


class PolicyFirewall:
    def __init__(self, specs: Mapping[str, ToolSpec]) -> None:
        raise NotImplementedError("TODO: implement PolicyFirewall.__init__")

    def authorize(
        self, call: ToolCall, granted_scopes: Collection[str] = ()
    ) -> Decision:
        raise NotImplementedError("TODO: implement PolicyFirewall.authorize")


class SecureToolRouter:
    def __init__(
        self,
        firewall: PolicyFirewall,
        tools: Mapping[str, Callable[..., object]],
        granted_scopes: Collection[str] = (),
    ) -> None:
        raise NotImplementedError("TODO: implement SecureToolRouter.__init__")

    def execute(self, call: ToolCall, approved: bool = False) -> object:
        raise NotImplementedError("TODO: implement SecureToolRouter.execute")


def build_context(
    system_prompt: str, user_text: str, retrieved: Sequence[str]
) -> list[Message]:
    raise NotImplementedError("TODO: implement build_context")


def render_messages(messages: Sequence[Message]) -> str:
    raise NotImplementedError("TODO: implement render_messages")
