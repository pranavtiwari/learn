"""Lesson 18-03: W3C trace context, span trees, critical path, tail sampling (starter)."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Mapping, Sequence

_TRACE_RE = re.compile(r"^[0-9a-f]{32}$")
_SPAN_RE = re.compile(r"^[0-9a-f]{16}$")
_FLAGS_RE = re.compile(r"^[0-9a-f]{2}$")


def _norm_hex(value: object, pattern: re.Pattern[str], what: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{what} must be a string")
    lowered = value.lower()
    if not pattern.match(lowered) or set(lowered) == {"0"}:
        raise ValueError(f"invalid {what}: {value!r}")
    return lowered


@dataclass(frozen=True)
class TraceContext:
    trace_id: str
    span_id: str
    sampled: bool = False
    tracestate: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "trace_id", _norm_hex(self.trace_id, _TRACE_RE, "trace_id"))
        object.__setattr__(self, "span_id", _norm_hex(self.span_id, _SPAN_RE, "span_id"))


def parse_traceparent(header: str) -> TraceContext:
    """Parse '00-<trace_id>-<span_id>-<flags>'; sampled = flags & 1."""
    raise NotImplementedError("TODO: implement parse_traceparent")


def format_traceparent(ctx: TraceContext) -> str:
    """Render the canonical traceparent header for a context."""
    raise NotImplementedError("TODO: implement format_traceparent")


def extract_context(headers: Mapping[str, str]) -> TraceContext | None:
    """Case-insensitive traceparent lookup; None when absent."""
    raise NotImplementedError("TODO: implement extract_context")


def inject_context(ctx: TraceContext, headers: Mapping[str, str] | None = None) -> dict[str, str]:
    """Return a new header dict with traceparent set from ctx."""
    raise NotImplementedError("TODO: implement inject_context")


@dataclass
class Span:
    name: str
    trace_id: str
    span_id: str
    parent_id: str | None
    service: str
    start_us: int
    end_us: int
    status: str = "ok"
    attributes: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("span name must be non-empty")
        self.trace_id = _norm_hex(self.trace_id, _TRACE_RE, "trace_id")
        self.span_id = _norm_hex(self.span_id, _SPAN_RE, "span_id")
        if self.parent_id is not None:
            self.parent_id = _norm_hex(self.parent_id, _SPAN_RE, "parent_id")
        for label, val in (("start_us", self.start_us), ("end_us", self.end_us)):
            if isinstance(val, bool) or not isinstance(val, int):
                raise ValueError(f"{label} must be an int")
        if self.end_us < self.start_us:
            raise ValueError("end_us must be >= start_us")
        if self.status not in ("ok", "error"):
            raise ValueError('status must be "ok" or "error"')
        self.attributes = dict(self.attributes)

    @property
    def duration_us(self) -> int:
        return self.end_us - self.start_us


def span_context(span: Span, sampled: bool = False) -> TraceContext:
    """TraceContext identifying this span."""
    raise NotImplementedError("TODO: implement span_context")


class Tracer:
    """Deterministic in-memory tracer with counter-based hex ids."""

    def __init__(self) -> None:
        self._counter = 0
        self._spans: list[Span] = []

    @property
    def spans(self) -> list[Span]:
        return list(self._spans)

    def start_span(
        self,
        name: str,
        parent: TraceContext | Span | None = None,
        service: str = "app",
        start_us: int = 0,
    ) -> Span:
        """Create a span (end == start until finished) inheriting the parent trace."""
        raise NotImplementedError("TODO: implement Tracer.start_span")

    def finish_span(self, span: Span, end_us: int, status: str = "ok") -> Span:
        """Set end/status, validate, and record the span."""
        raise NotImplementedError("TODO: implement Tracer.finish_span")


def build_children(spans: Sequence[Span]) -> dict[str, list[Span]]:
    """Map parent_id -> children sorted by (start_us, span_id); duplicates raise."""
    raise NotImplementedError("TODO: implement build_children")


def self_time_us(span: Span, children: Sequence[Span]) -> int:
    """Span duration minus the union of child intervals clipped to the span."""
    raise NotImplementedError("TODO: implement self_time_us")


def critical_path(spans: Sequence[Span]) -> list[Span]:
    """Root-to-leaf path maximizing total self-time (ties by span-id sequence)."""
    raise NotImplementedError("TODO: implement critical_path")


def trace_duration_us(spans: Sequence[Span]) -> int:
    """max(end) - min(start); 0 when empty."""
    raise NotImplementedError("TODO: implement trace_duration_us")


def is_error_trace(spans: Sequence[Span]) -> bool:
    """True when any span has status 'error'."""
    raise NotImplementedError("TODO: implement is_error_trace")


@dataclass(frozen=True)
class TailSamplingPolicy:
    keep_all_errors: bool = True
    slow_threshold_us: int | None = None
    probabilistic_rate: float = 0.0

    def __post_init__(self) -> None:
        if isinstance(self.probabilistic_rate, bool) or not (0.0 <= float(self.probabilistic_rate) <= 1.0):
            raise ValueError("probabilistic_rate must be in [0, 1]")
        if self.slow_threshold_us is not None and (
            isinstance(self.slow_threshold_us, bool)
            or not isinstance(self.slow_threshold_us, int)
            or self.slow_threshold_us < 0
        ):
            raise ValueError("slow_threshold_us must be a non-negative int or None")


def should_sample_trace(spans: Sequence[Span], policy: TailSamplingPolicy) -> bool:
    """Tail decision: errors, then slow, then deterministic hash fraction."""
    raise NotImplementedError("TODO: implement should_sample_trace")
