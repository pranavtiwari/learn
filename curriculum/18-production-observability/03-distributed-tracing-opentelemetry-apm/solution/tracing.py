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
    if not isinstance(header, str):
        raise ValueError("traceparent must be a string")
    parts = header.strip().split("-")
    if len(parts) != 4:
        raise ValueError("traceparent must have 4 fields")
    version, trace_id, span_id, flags = parts
    if version != "00":
        raise ValueError(f"unsupported traceparent version {version!r}")
    flags_norm = flags.lower()
    if not _FLAGS_RE.match(flags_norm):
        raise ValueError(f"invalid flags {flags!r}")
    return TraceContext(trace_id=trace_id, span_id=span_id, sampled=bool(int(flags_norm, 16) & 1))


def format_traceparent(ctx: TraceContext) -> str:
    """Render the canonical traceparent header for a context."""
    return f"00-{ctx.trace_id}-{ctx.span_id}-{'01' if ctx.sampled else '00'}"


def extract_context(headers: Mapping[str, str]) -> TraceContext | None:
    """Case-insensitive traceparent lookup; None when absent."""
    for key, value in headers.items():
        if key.lower() == "traceparent":
            return parse_traceparent(value)
    return None


def inject_context(ctx: TraceContext, headers: Mapping[str, str] | None = None) -> dict[str, str]:
    """Return a new header dict with traceparent set from ctx."""
    out = dict(headers) if headers else {}
    out["traceparent"] = format_traceparent(ctx)
    return out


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
    return TraceContext(trace_id=span.trace_id, span_id=span.span_id, sampled=sampled)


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
        if isinstance(start_us, bool) or not isinstance(start_us, int):
            raise ValueError("start_us must be an int")
        self._counter += 1
        span_id = f"{self._counter:016x}"
        if isinstance(parent, Span):
            parent_ctx = span_context(parent)
        elif isinstance(parent, TraceContext):
            parent_ctx = parent
        elif parent is None:
            parent_ctx = None
        else:
            raise ValueError("parent must be a Span, TraceContext, or None")
        if parent_ctx is not None:
            return Span(name=name, trace_id=parent_ctx.trace_id, span_id=span_id, parent_id=parent_ctx.span_id, service=service, start_us=start_us, end_us=start_us)
        trace_id = f"{self._counter:032x}"
        return Span(name=name, trace_id=trace_id, span_id=span_id, parent_id=None, service=service, start_us=start_us, end_us=start_us)

    def finish_span(self, span: Span, end_us: int, status: str = "ok") -> Span:
        """Set end/status, validate, and record the span."""
        if isinstance(end_us, bool) or not isinstance(end_us, int) or end_us < span.start_us:
            raise ValueError("end_us must be an int >= start_us")
        finished = Span(name=span.name, trace_id=span.trace_id, span_id=span.span_id, parent_id=span.parent_id, service=span.service, start_us=span.start_us, end_us=end_us, status=status, attributes=dict(span.attributes))
        self._spans.append(finished)
        return finished


def build_children(spans: Sequence[Span]) -> dict[str, list[Span]]:
    """Map parent_id -> children sorted by (start_us, span_id); duplicates raise."""
    seen: set[str] = set()
    children: dict[str, list[Span]] = {}
    for span in spans:
        if span.span_id in seen:
            raise ValueError(f"duplicate span_id {span.span_id!r}")
        seen.add(span.span_id)
        if span.parent_id is not None:
            children.setdefault(span.parent_id, []).append(span)
    for lst in children.values():
        lst.sort(key=lambda sp: (sp.start_us, sp.span_id))
    return children


def self_time_us(span: Span, children: Sequence[Span]) -> int:
    """Span duration minus the union of child intervals clipped to the span."""
    intervals = []
    for child in children:
        lo, hi = max(child.start_us, span.start_us), min(child.end_us, span.end_us)
        if hi > lo:
            intervals.append((lo, hi))
    intervals.sort()
    used = 0
    cur_lo = cur_hi = None
    for lo, hi in intervals:
        if cur_lo is None:
            cur_lo, cur_hi = lo, hi
        elif lo <= cur_hi:
            cur_hi = max(cur_hi, hi)
        else:
            used += cur_hi - cur_lo
            cur_lo, cur_hi = lo, hi
    if cur_lo is not None:
        used += cur_hi - cur_lo
    return span.duration_us - used


def critical_path(spans: Sequence[Span]) -> list[Span]:
    """Root-to-leaf path maximizing total self-time (ties by span-id sequence)."""
    if not spans:
        return []
    children = build_children(spans)
    ids = {sp.span_id for sp in spans}
    roots = sorted((sp for sp in spans if sp.parent_id is None or sp.parent_id not in ids), key=lambda sp: sp.span_id)
    best: list[Span] = []
    best_score = -1
    # iterative DFS over root-to-leaf paths
    pending = [(root, [root], self_time_us(root, children.get(root.span_id, [])), frozenset([root.span_id])) for root in reversed(roots)]
    while pending:
        node, path, score, seen = pending.pop()
        kids = [k for k in children.get(node.span_id, []) if k.span_id not in seen]
        if not kids:
            ids_seq = tuple(x.span_id for x in path)
            if score > best_score or (score == best_score and ids_seq < tuple(x.span_id for x in best)):
                best, best_score = list(path), score
            continue
        for kid in reversed(kids):
            pending.append((kid, path + [kid], score + self_time_us(kid, children.get(kid.span_id, [])), seen | {kid.span_id}))
    return best


def trace_duration_us(spans: Sequence[Span]) -> int:
    """max(end) - min(start); 0 when empty."""
    if not spans:
        return 0
    return max(sp.end_us for sp in spans) - min(sp.start_us for sp in spans)


def is_error_trace(spans: Sequence[Span]) -> bool:
    """True when any span has status 'error'."""
    return any(sp.status == "error" for sp in spans)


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
    if not spans:
        return False
    if policy.keep_all_errors and is_error_trace(spans):
        return True
    if policy.slow_threshold_us is not None and trace_duration_us(spans) >= policy.slow_threshold_us:
        return True
    if policy.probabilistic_rate <= 0.0:
        return False
    if policy.probabilistic_rate >= 1.0:
        return True
    digest = hashlib.md5(spans[0].trace_id.encode()).digest()
    bucket = int.from_bytes(digest[:8], "big") % 10_000
    return bucket / 10_000 < policy.probabilistic_rate
