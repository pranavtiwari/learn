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
    material = f"{salt or flag_key}:{flag_key}:{user_id}"
    digest = hashlib.md5(material.encode()).digest()
    return int.from_bytes(digest[:8], "big") % 100


def _rule_matches(rule: object, attributes: Mapping[str, object]) -> bool:
    """True when a (possibly corrupt) rule matches; corrupt rules never match."""
    try:
        attribute = rule.attribute  # type: ignore[attr-defined]
        operator = rule.operator  # type: ignore[attr-defined]
        values = rule.values  # type: ignore[attr-defined]
    except AttributeError:
        return False
    if operator not in OPERATORS or not isinstance(attribute, str) or not attribute:
        return False
    if not isinstance(values, (tuple, list)) or not values:
        return False
    if attribute not in attributes:
        return False
    actual = str(attributes[attribute])
    vals = [str(v) for v in values]
    if operator == "eq":
        return actual == vals[0]
    if operator == "neq":
        return actual != vals[0]
    if operator == "in":
        return actual in vals
    if operator == "not_in":
        return actual not in vals
    if operator == "prefix":
        return actual.startswith(vals[0])
    if operator == "suffix":
        return actual.endswith(vals[0])
    return False


class FlagEngine:
    """Deterministic flag evaluator with safe fallbacks."""

    def __init__(self, flags: Iterable[Flag] = ()) -> None:
        self._flags: dict[str, Flag] = {}
        for flag in flags:
            self.add_flag(flag)

    def add_flag(self, flag: Flag) -> None:
        """Register a flag; duplicate keys raise ValueError."""
        if not isinstance(flag, Flag):
            raise ValueError("flag must be a Flag")
        if flag.key in self._flags:
            raise ValueError(f"duplicate flag key {flag.key!r}")
        self._flags[flag.key] = flag

    def evaluate(
        self, flag_key: str, user_id: str, attributes: Mapping[str, object] | None = None
    ) -> Evaluation:
        """kill_switch -> rules -> rollout -> safe default; never raises on bad data."""
        user = user_id if isinstance(user_id, str) else str(user_id)
        flag = self._flags.get(flag_key) if isinstance(flag_key, str) else None
        if flag is None:
            return Evaluation(False, "default", flag_key if isinstance(flag_key, str) else str(flag_key), user)
        if flag.kill_switch:
            return Evaluation(False, "kill_switch", flag.key, user)
        attrs: Mapping[str, object] = attributes if isinstance(attributes, Mapping) else {}
        for rule in flag.rules or ():
            try:
                if _rule_matches(rule, attrs):
                    return Evaluation(bool(getattr(rule, "result", True)), "rule", flag.key, user)
            except Exception:
                continue
        enabled = consistent_bucket(flag.key, user, flag.salt) < flag.rollout_percent
        return Evaluation(bool(enabled), "rollout", flag.key, user)

    def is_enabled(
        self, flag_key: str, user_id: str, attributes: Mapping[str, object] | None = None
    ) -> bool:
        """Boolean convenience wrapper around evaluate."""
        return self.evaluate(flag_key, user_id, attributes).value
