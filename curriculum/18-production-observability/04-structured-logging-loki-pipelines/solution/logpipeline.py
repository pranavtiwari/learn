"""Lesson 18-04: structured JSON logs, redaction, Loki-style queries (starter)."""

from __future__ import annotations

import copy
import json
import math
import re
from typing import Mapping

REDACTED = "***REDACTED***"
LEVELS: dict[str, int] = {"DEBUG": 10, "INFO": 20, "WARN": 30, "ERROR": 40}

_LABEL_KEY_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")
_SENSITIVE_KEY_RE = re.compile(r"password|secret|token|api[_-]?key|authorization|credit[_-]?card", re.IGNORECASE)
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_BEARER_RE = re.compile(r"(Bearer\s+)\S+", re.IGNORECASE)
_ASSIGN_RE = re.compile(r"((?:password|api[_-]?key|secret|token)\s*[:=]\s*)\S+", re.IGNORECASE)
_AWS_RE = re.compile(r"AKIA[0-9A-Z]{16}")
_CARD_RE = re.compile(r"\b(?:\d[ -]?){12,18}\d\b")
_IDENT_RE = re.compile(r"0x[0-9a-fA-F]+|\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b|\b\d{6,}\b")


def _check_level(level: object) -> str:
    if not isinstance(level, str) or level not in LEVELS:
        raise ValueError(f"invalid level {level!r}; expected one of {sorted(LEVELS)}")
    return level


def _validate_labels(labels: Mapping[str, str] | None) -> dict[str, str]:
    if labels is None:
        return {}
    out: dict[str, str] = {}
    for key, value in labels.items():
        if not isinstance(key, str) or not _LABEL_KEY_RE.match(key):
            raise ValueError(f"invalid label key {key!r}")
        if not isinstance(value, str):
            raise ValueError(f"label value for {key!r} must be a string")
        out[key] = value
    return out


def redact_text(text: str) -> str:
    """Redact credentials, AWS keys, card-like runs, and emails inside text."""
    if not isinstance(text, str):
        raise ValueError("text must be a string")
    out = _ASSIGN_RE.sub(r"\g<1>" + REDACTED, text)
    out = _BEARER_RE.sub(r"\g<1>" + REDACTED, out)
    out = _AWS_RE.sub(REDACTED, out)
    def _card(m):
        digits = re.sub(r"\D", "", m.group(0))
        return REDACTED if 13 <= len(digits) <= 19 else m.group(0)
    out = _CARD_RE.sub(_card, out)
    out = _EMAIL_RE.sub("[EMAIL]", out)
    return out


def redact_value(key: object, value: object) -> object:
    """Deep-copy value, redacting sensitive keys and string contents."""
    if isinstance(key, str) and _SENSITIVE_KEY_RE.search(key):
        return REDACTED
    if isinstance(value, dict):
        return {k: redact_value(k, v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_value(None, v) for v in value]
    if isinstance(value, tuple):
        return [redact_value(None, v) for v in value]
    if isinstance(value, str):
        return redact_text(value)
    return copy.deepcopy(value)


def make_log(
    level: str,
    message: str,
    logger: str = "app",
    timestamp: float = 0.0,
    trace_id: str | None = None,
    labels: Mapping[str, str] | None = None,
    fields: Mapping[str, object] | None = None,
) -> dict:
    """Build a validated, redacted structured log entry dict."""
    lvl = _check_level(level)
    if not isinstance(message, str):
        raise ValueError("message must be a string")
    if not isinstance(logger, str) or not logger:
        raise ValueError("logger must be a non-empty string")
    if isinstance(timestamp, bool) or not isinstance(timestamp, (int, float)) or not math.isfinite(float(timestamp)):
        raise ValueError("timestamp must be a finite number")
    clean_labels = _validate_labels(labels)
    entry: dict[str, object] = {
        "timestamp": float(timestamp),
        "level": lvl,
        "message": redact_text(message),
        "logger": logger,
        "labels": {k: redact_text(v) for k, v in clean_labels.items()},
        "fields": redact_value(None, dict(fields)) if fields else {},
    }
    if trace_id is not None:
        if not isinstance(trace_id, str) or not trace_id:
            raise ValueError("trace_id must be a non-empty string or None")
        entry["trace_id"] = trace_id
    return entry


def serialize(entry: Mapping[str, object]) -> str:
    """Deterministic JSON (sorted keys) for a log entry."""
    return json.dumps(dict(entry), sort_keys=True, separators=(",", ":"), default=str)


def parse_log_line(line: str) -> dict:
    """Parse and validate one JSON log line into a redacted entry dict."""
    try:
        data = json.loads(line)
    except (json.JSONDecodeError, TypeError) as exc:
        raise ValueError(f"invalid JSON log line: {exc}") from None
    if not isinstance(data, dict):
        raise ValueError("log line must be a JSON object")
    lvl = _check_level(data.get("level"))
    message = data.get("message")
    if not isinstance(message, str):
        raise ValueError("log entry requires a string 'message'")
    labels = data.get("labels") or {}
    if not isinstance(labels, dict):
        raise ValueError("'labels' must be an object")
    fields = data.get("fields") or {}
    if not isinstance(fields, dict):
        raise ValueError("'fields' must be an object")
    ts = data.get("timestamp", 0.0)
    return make_log(lvl, message, logger=str(data.get("logger") or "app"), timestamp=ts, trace_id=data.get("trace_id"), labels=labels, fields=fields)


class LogCollector:
    """In-memory log store with Loki-style label queries and rate metrics."""

    def __init__(self) -> None:
        self._entries: list[dict] = []

    @property
    def entries(self) -> list[dict]:
        """Deep copies of stored entries in ingestion order."""
        return copy.deepcopy(self._entries)

    def add(self, entry: Mapping[str, object]) -> dict:
        """Validate + redact + store an entry; returns the stored copy."""
        stored = parse_log_line(serialize(entry)) if not ("level" in entry and "message" in entry) else make_log(
            str(entry["level"]), str(entry["message"]), logger=str(entry.get("logger") or "app"),
            timestamp=entry.get("timestamp", 0.0), trace_id=entry.get("trace_id"),
            labels=entry.get("labels") or {}, fields=entry.get("fields") or {},
        )
        self._entries.append(stored)
        return copy.deepcopy(stored)

    def add_line(self, line: str) -> dict:
        """Parse a JSON line (see parse_log_line) and store it."""
        stored = parse_log_line(line)
        self._entries.append(stored)
        return copy.deepcopy(stored)

    def query(
        self,
        labels: Mapping[str, str] | None = None,
        min_level: str | None = None,
        trace_id: str | None = None,
        regex: str | None = None,
        contains: str | None = None,
    ) -> list[dict]:
        """AND-combined filters over stored entries, in ingestion order."""
        wanted = _validate_labels(labels) if labels else {}
        min_rank = LEVELS[_check_level(min_level)] if min_level is not None else None
        pattern = None
        if regex is not None:
            try:
                pattern = re.compile(regex)
            except re.error as exc:
                raise ValueError(f"invalid regex: {exc}") from None
        out: list[dict] = []
        for entry in self._entries:
            if wanted and any(entry["labels"].get(k) != v for k, v in wanted.items()):
                continue
            if min_rank is not None and LEVELS[entry["level"]] < min_rank:
                continue
            if trace_id is not None and entry.get("trace_id") != trace_id:
                continue
            if pattern is not None and not pattern.search(entry["message"]):
                continue
            if contains is not None and contains not in entry["message"]:
                continue
            out.append(copy.deepcopy(entry))
        return out

    def count_over_time(
        self,
        start: float,
        end: float,
        labels: Mapping[str, str] | None = None,
        min_level: str | None = None,
        trace_id: str | None = None,
    ) -> int:
        """Count matching entries with start <= timestamp < end."""
        for name, val in (("start", start), ("end", end)):
            if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(float(val)):
                raise ValueError(f"{name} must be a finite number")
        if float(end) < float(start):
            raise ValueError("end must be >= start")
        matched = self.query(labels=labels, min_level=min_level, trace_id=trace_id)
        return sum(1 for e in matched if float(start) <= e["timestamp"] < float(end))

    def rate(
        self,
        start: float,
        end: float,
        labels: Mapping[str, str] | None = None,
        min_level: str | None = None,
        trace_id: str | None = None,
    ) -> float:
        """count_over_time / (end - start)."""
        if float(end) <= float(start):
            raise ValueError("end must be > start for rate")
        return self.count_over_time(start, end, labels=labels, min_level=min_level, trace_id=trace_id) / (float(end) - float(start))
