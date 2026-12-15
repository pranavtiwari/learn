"""Lesson 00-03 Reference Solution: structured logging and minimization."""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar, Token
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, TypeVar

T = TypeVar("T")

_correlation_id: ContextVar[str | None] = ContextVar(
    "correlation_id", default=None
)

_RESERVED_KEYS = frozenset({"timestamp", "level", "event", "correlation_id"})


def get_correlation_id() -> str | None:
    """Return the current correlation ID, or None if unset."""
    return _correlation_id.get()


def set_correlation_id(value: str | None) -> Token:
    """Set the current correlation ID and return the reset token."""
    return _correlation_id.set(value)


@contextmanager
def correlation_scope(cid: str) -> Iterator[None]:
    """Set `cid` for the block, then restore the previous value on exit."""
    token = _correlation_id.set(cid)
    try:
        yield
    finally:
        _correlation_id.reset(token)


def new_correlation_id() -> str:
    """Return a fresh correlation ID (uuid4 hex)."""
    return uuid.uuid4().hex


def _json_safe(value: Any) -> Any:
    """Recursively convert `value` to a JSON-safe value."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Exception):
        return f"{type(value).__name__}: {value}"
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return [_json_safe(v) for v in value]
    # bytes and every other unknown object: repr() is always a str.
    return repr(value)


@dataclass
class StructuredLogger:
    """Emit structured log records to a sink callable."""

    sink: Callable[[dict], None]

    def _emit(self, level: str, event: str, fields: dict) -> None:
        if not isinstance(event, str) or not event:
            raise ValueError("event must be a non-empty string")
        shadowed = _RESERVED_KEYS.intersection(fields)
        if shadowed:
            raise ValueError(
                f"fields may not shadow reserved keys: {sorted(shadowed)}"
            )
        record: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": level,
            "event": event,
            "correlation_id": get_correlation_id(),
        }
        for key, value in fields.items():
            record[key] = _json_safe(value)
        self.sink(dict(record))

    @staticmethod
    def _split_event(args: tuple, fields: dict) -> tuple[str, dict]:
        """Resolve the event argument from `*args` / `**fields`.

        Taking `event` via `*args` (rather than a named parameter) means a
        duplicate `event=` keyword lands in `fields`, where `_emit` rejects
        it as a reserved-key shadow with `ValueError` instead of Python's
        argument-binding `TypeError`. `logger.info(event="x")` still works.
        """
        if len(args) > 1:
            raise TypeError("expected exactly one event argument")
        if args:
            return args[0], fields
        if "event" not in fields:
            raise TypeError("missing required event argument")
        fields = dict(fields)
        return fields.pop("event"), fields

    def debug(self, *args: str, **fields: Any) -> None:
        event, fields = self._split_event(args, fields)
        self._emit("DEBUG", event, fields)

    def info(self, *args: str, **fields: Any) -> None:
        event, fields = self._split_event(args, fields)
        self._emit("INFO", event, fields)

    def warning(self, *args: str, **fields: Any) -> None:
        event, fields = self._split_event(args, fields)
        self._emit("WARNING", event, fields)

    def error(self, *args: str, **fields: Any) -> None:
        event, fields = self._split_event(args, fields)
        self._emit("ERROR", event, fields)


def format_record(record: dict) -> str:
    """Serialize a log record to a single-line JSON string."""
    return json.dumps(record, sort_keys=True, default=str)


def find_first_bad(
    items: Sequence[T], is_bad: Callable[[T], bool]
) -> int | None:
    """Binary-search the first bad index in a False*True* sequence.

    Return None if no element is bad. Exceptions from `is_bad` propagate.
    Invariant: indices in [0, lo) are known good, indices in [hi, n) are
    known bad (hi == n is the "no bad found yet" sentinel). When lo == hi,
    lo is the lower bound: the first bad index, or n if there is none.
    """
    lo = 0
    hi = len(items)
    while lo < hi:
        mid = (lo + hi) // 2
        if is_bad(items[mid]):
            hi = mid
        else:
            lo = mid + 1
    if lo < len(items):
        return lo
    return None


def minimal_reproducer(
    items: list, fails: Callable[[list], bool]
) -> list:
    """Greedily shrink `items` to a 1-minimal list for which `fails` holds.

    Repeatedly try removing each single element; keep a removal whenever
    the remainder still fails. Stop when a full pass removes nothing, so
    removing any one remaining element makes the list pass. If the input
    does not fail at all, return it unchanged (as a copy).
    """
    current = list(items)
    if not fails(list(current)):
        return list(current)

    changed = True
    while changed:
        changed = False
        i = 0
        while i < len(current):
            candidate = current[:i] + current[i + 1 :]
            if fails(list(candidate)):
                current = candidate
                changed = True
                # Do not advance i: the next element shifted into slot i.
            else:
                i += 1
    return current
