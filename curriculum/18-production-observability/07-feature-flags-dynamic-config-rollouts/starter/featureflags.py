"""Lesson 18-07: deterministic feature flags, rollouts, kill switches (starter)."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence

OPERATORS = ("eq", "neq", "in", "not_in", "prefix", "suffix")


@dataclass(frozen=True)
class TargetingRule:
    """Ordered targeting rule: first match wins."""

    attribute: str
    operator: str
    values: tuple[str, ...]
    result: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.attribute, str) or not self.attribute:
            raise ValueError("rule attribute must be non-empty")
        if self.operator not in OPERATORS:
            raise ValueError(f"invalid operator {self.operator!r}; expected one of {OPERATORS}")
        if not self.values or any(not isinstance(v, str) for v in self.values):
            raise ValueError("rule values must be a non-empty tuple of strings")
        if self.operator in ("eq", "neq", "prefix", "suffix") and len(self.values) != 1:
            raise ValueError(f"operator {self.operator!r} requires exactly one value")


@dataclass(frozen=True)
class Flag:
    key: str
    default: bool = False
    rollout_percent: int = 100
    rules: tuple[TargetingRule, ...] = ()
    kill_switch: bool = False
    salt: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.key, str) or not self.key.strip():
            raise ValueError("flag key must be non-empty")
        if isinstance(self.rollout_percent, bool) or not isinstance(self.rollout_percent, int) or not (0 <= self.rollout_percent <= 100):
            raise ValueError("rollout_percent must be an int in [0, 100]")
        if not isinstance(self.default, bool) or not isinstance(self.kill_switch, bool):
            raise ValueError("default and kill_switch must be bool")


@dataclass(frozen=True)
class Evaluation:
    value: bool
    reason: str  # "kill_switch" | "rule" | "rollout" | "default"
    flag_key: str
    user_id: str


def consistent_bucket(flag_key: str, user_id: str, salt: str = "") -> int:
    """Deterministic bucket in [0, 99] from md5(salt-or-key : key : user)."""
    raise NotImplementedError("TODO: implement consistent_bucket")


def _rule_matches(rule: object, attributes: Mapping[str, object]) -> bool:
    """True when a (possibly corrupt) rule matches; corrupt rules never match."""
    raise NotImplementedError("TODO: implement _rule_matches")


class FlagEngine:
    """Deterministic flag evaluator with safe fallbacks."""

    def __init__(self, flags: Iterable[Flag] = ()) -> None:
        self._flags: dict[str, Flag] = {}
        for flag in flags:
            self.add_flag(flag)

    def add_flag(self, flag: Flag) -> None:
        """Register a flag; duplicate keys raise ValueError."""
        raise NotImplementedError("TODO: implement FlagEngine.add_flag")

    def evaluate(
        self, flag_key: str, user_id: str, attributes: Mapping[str, object] | None = None
    ) -> Evaluation:
        """kill_switch -> rules -> rollout -> safe default; never raises on bad data."""
        raise NotImplementedError("TODO: implement FlagEngine.evaluate")

    def is_enabled(
        self, flag_key: str, user_id: str, attributes: Mapping[str, object] | None = None
    ) -> bool:
        """Boolean convenience wrapper around evaluate."""
        raise NotImplementedError("TODO: implement FlagEngine.is_enabled")
