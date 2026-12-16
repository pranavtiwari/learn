"""Lesson 18-01: metrics registry, histograms, and PromQL-style helpers (starter)."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Mapping, Sequence

DEFAULT_BUCKETS: tuple[float, ...] = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)
_NAME_RE = re.compile(r"^[a-zA-Z_:][a-zA-Z0-9_:]*$")


class CardinalityError(ValueError):
    """Raised when a new series would exceed the registry cardinality limit."""


@dataclass(frozen=True)
class HistogramSnapshot:
    """Cumulative histogram view: counts[i] is observations <= buckets[i]."""

    buckets: tuple[float, ...]
    counts: tuple[int, ...]
    total_count: int
    sum: float


def _check_number(value: object, *, allow_negative: bool = True, what: str = "value") -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{what} must be a number")
    result = float(value)
    if not math.isfinite(result) or (not allow_negative and result < 0):
        raise ValueError(f"{what} must be finite" + ("" if allow_negative else " and >= 0"))
    return result


def _validate_labels(labels: Mapping[str, str] | None) -> tuple[tuple[str, str], ...]:
    if labels is None:
        return ()
    items = []
    for key, val in labels.items():
        if not isinstance(key, str) or not _NAME_RE.match(key):
            raise ValueError(f"invalid label name {key!r}")
        if not isinstance(val, str):
            raise ValueError(f"label value for {key!r} must be a string")
        items.append((key, val))
    return tuple(sorted(items))


def _validate_buckets(buckets: Sequence[float]) -> tuple[float, ...]:
    out = tuple(_check_number(b, allow_negative=False, what="bucket") for b in buckets)
    if not out or any(b <= 0 for b in out) or any(y <= x for x, y in zip(out, out[1:])):
        raise ValueError("buckets must be positive and strictly ascending")
    return out


class MetricsRegistry:
    """In-memory Counter/Gauge/Histogram registry with a cardinality guard."""

    def __init__(self, max_series: int = 1000) -> None:
        if isinstance(max_series, bool) or not isinstance(max_series, int) or max_series < 1:
            raise ValueError("max_series must be a positive int")
        self._max_series = max_series
        self._counters: dict[tuple[str, tuple[tuple[str, str], ...]], float] = {}
        self._gauges: dict[tuple[str, tuple[tuple[str, str], ...]], float] = {}
        self._histograms: dict[
            tuple[str, tuple[tuple[str, str], ...]],
            tuple[tuple[float, ...], list[int], float, int],
        ] = {}

    def _key(self, name: str, labels: Mapping[str, str] | None) -> tuple[str, tuple[tuple[str, str], ...]]:
        if not isinstance(name, str) or not _NAME_RE.match(name):
            raise ValueError(f"invalid metric name {name!r}")
        return (name, _validate_labels(labels))

    def _check_cardinality(self, key: tuple[str, tuple[tuple[str, str], ...]], store: dict) -> None:
        if key not in store and self.series_count() >= self._max_series:
            raise CardinalityError(f"series limit {self._max_series} exceeded for {key[0]!r}")

    def inc_counter(self, name: str, amount: float = 1.0, labels: Mapping[str, str] | None = None) -> float:
        """Add a non-negative amount to a counter; returns the new value."""
        amount = _check_number(amount, allow_negative=False, what="counter amount")
        key = self._key(name, labels)
        self._check_cardinality(key, self._counters)
        self._counters[key] = self._counters.get(key, 0.0) + amount
        return self._counters[key]

    def set_gauge(self, name: str, value: float, labels: Mapping[str, str] | None = None) -> float:
        """Set a gauge; returns the new value."""
        value = _check_number(value, what="gauge value")
        key = self._key(name, labels)
        self._check_cardinality(key, self._gauges)
        self._gauges[key] = value
        return value

    def add_gauge(self, name: str, amount: float, labels: Mapping[str, str] | None = None) -> float:
        """Add amount (may be negative) to a gauge; returns the new value."""
        amount = _check_number(amount, what="gauge amount")
        key = self._key(name, labels)
        self._check_cardinality(key, self._gauges)
        self._gauges[key] = self._gauges.get(key, 0.0) + amount
        return self._gauges[key]

    def get(self, name: str, labels: Mapping[str, str] | None = None) -> float:
        """Counter/gauge value, or 0.0 when absent."""
        key = self._key(name, labels)
        if key in self._counters:
            return self._counters[key]
        return self._gauges.get(key, 0.0)

    def observe_histogram(
        self, name: str, value: float, labels: Mapping[str, str] | None = None,
        buckets: Sequence[float] = DEFAULT_BUCKETS,
    ) -> HistogramSnapshot:
        """Record an observation; returns the cumulative snapshot."""
        value = _check_number(value, allow_negative=False, what="histogram value")
        bounds = _validate_buckets(buckets)
        key = self._key(name, labels)
        self._check_cardinality(key, self._histograms)
        entry = self._histograms.get(key)
        if entry is None:
            entry = (bounds, [0] * (len(bounds) + 1), 0.0, 0)
            self._histograms[key] = entry
        elif entry[0] != bounds:
            raise ValueError("histogram buckets differ for existing series")
        _, counts, total, n = entry
        idx = next((i for i, b in enumerate(bounds) if value <= b), len(bounds))
        counts[idx] += 1
        self._histograms[key] = (bounds, counts, total + value, n + 1)
        return self.histogram(name, labels)

    def histogram(self, name: str, labels: Mapping[str, str] | None = None) -> HistogramSnapshot:
        """Snapshot for a histogram (empty snapshot when absent)."""
        key = self._key(name, labels)
        entry = self._histograms.get(key)
        if entry is None:
            return HistogramSnapshot(buckets=DEFAULT_BUCKETS, counts=(0,) * len(DEFAULT_BUCKETS), total_count=0, sum=0.0)
        bounds, raw_counts, total, n = entry
        cumulative: list[int] = []
        running = 0
        for c in raw_counts[: len(bounds)]:
            running += c
            cumulative.append(running)
        return HistogramSnapshot(buckets=bounds, counts=tuple(cumulative), total_count=n, sum=total)

    def series_count(self) -> int:
        """Total counter + gauge + histogram series."""
        return len(self._counters) + len(self._gauges) + len(self._histograms)

    def exposition(self) -> str:
        """Prometheus text exposition, deterministically sorted."""
        def fmt_labels(items, extra=None):
            pairs = list(items) + ([extra] if extra else [])
            pairs.sort(key=lambda kv: kv[0])
            if not pairs:
                return ""
            inner = ",".join(f'{k}="{v}"' for k, v in pairs)
            return "{" + inner + "}"
        lines: list[tuple[str, str, str]] = []
        for (name, labels), value in self._counters.items():
            lines.append((name, fmt_labels(labels), f"{name}{fmt_labels(labels)} {value:g}"))
        for (name, labels), value in self._gauges.items():
            lines.append((name, fmt_labels(labels), f"{name}{fmt_labels(labels)} {value:g}"))
        for (name, labels), (bounds, raw, total, n) in self._histograms.items():
            snap = self.histogram(name, dict(labels))
            for b, cum in zip(bounds, snap.counts):
                le = f"{b:g}"
                lines.append((f"{name}_bucket", fmt_labels(labels, ("le", le)), f"{name}_bucket{fmt_labels(labels, ('le', le))} {cum}"))
            inf_labels = fmt_labels(labels, ("le", "+Inf"))
            lines.append((f"{name}_bucket", inf_labels, f"{name}_bucket{inf_labels} {n}"))
            lines.append((f"{name}_sum", fmt_labels(labels), f"{name}_sum{fmt_labels(labels)} {total:g}"))
            lines.append((f"{name}_count", fmt_labels(labels), f"{name}_count{fmt_labels(labels)} {n}"))
        lines.sort(key=lambda t: (t[0], t[1]))
        return "".join(line + "\n" for _, _, line in lines)


def counter_rate(
    samples: Sequence[tuple[float, float]], window_start: float, window_end: float
) -> float:
    """Reset-aware per-second rate over samples inside [window_start, window_end]."""
    start = _check_number(window_start, what="window_start")
    end = _check_number(window_end, what="window_end")
    if end < start:
        raise ValueError("window_end must be >= window_start")
    pts = []
    for ts, val in samples:
        t = _check_number(ts, what="sample timestamp")
        v = _check_number(val, allow_negative=False, what="sample value")
        if start <= t <= end:
            pts.append((t, v))
    pts.sort(key=lambda p: p[0])
    if len(pts) < 2 or pts[-1][0] == pts[0][0]:
        return 0.0
    increase = 0.0
    for (_, prev), (_, curr) in zip(pts, pts[1:]):
        increase += (curr - prev) if curr >= prev else curr
    return increase / (pts[-1][0] - pts[0][0])


def histogram_quantile(q: float, buckets: Sequence[float], counts: Sequence[int]) -> float:
    """Prometheus-style linear interpolation over cumulative bucket counts."""
    if isinstance(q, bool) or not isinstance(q, (int, float)) or not math.isfinite(float(q)) or not (0.0 <= float(q) <= 1.0):
        raise ValueError("q must be in [0, 1]")
    bounds = _validate_buckets(buckets)
    cum = tuple(counts)
    if len(cum) != len(bounds):
        raise ValueError("counts must align with buckets")
    for c in cum:
        if isinstance(c, bool) or not isinstance(c, int) or c < 0:
            raise ValueError("counts must be non-negative ints")
    if any(y < x for x, y in zip(cum, cum[1:])):
        raise ValueError("counts must be cumulative (non-decreasing)")
    total = cum[-1] if cum else 0
    if total == 0:
        return float("nan")
    rank = float(q) * total
    prev_cum = 0
    prev_bound = 0.0
    for bound, c in zip(bounds, cum):
        if c >= rank:
            in_bucket = c - prev_cum
            if in_bucket == 0:
                return float(bound)
            if rank == prev_cum:
                return float(prev_bound)
            return prev_bound + (bound - prev_bound) * (rank - prev_cum) / in_bucket
        prev_cum = c
        prev_bound = float(bound)
    return float(bounds[-1])


def sum_by_label(
    series: Sequence[tuple[Mapping[str, str], float]], label: str
) -> dict[str, float]:
    """Sum values grouped by label value (missing label groups under '')."""
    if not isinstance(label, str) or not _NAME_RE.match(label):
        raise ValueError(f"invalid label name {label!r}")
    out: dict[str, float] = {}
    for labels, value in series:
        v = _check_number(value, what="series value")
        key_val = labels.get(label, "")
        if not isinstance(key_val, str):
            raise ValueError("label values must be strings")
        out[key_val] = out.get(key_val, 0.0) + v
    return out
