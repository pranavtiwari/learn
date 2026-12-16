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
        raise NotImplementedError("TODO: implement MetricsRegistry._check_cardinality")

    def inc_counter(self, name: str, amount: float = 1.0, labels: Mapping[str, str] | None = None) -> float:
        """Add a non-negative amount to a counter; returns the new value."""
        raise NotImplementedError("TODO: implement inc_counter")

    def set_gauge(self, name: str, value: float, labels: Mapping[str, str] | None = None) -> float:
        """Set a gauge; returns the new value."""
        raise NotImplementedError("TODO: implement set_gauge")

    def add_gauge(self, name: str, amount: float, labels: Mapping[str, str] | None = None) -> float:
        """Add amount (may be negative) to a gauge; returns the new value."""
        raise NotImplementedError("TODO: implement add_gauge")

    def get(self, name: str, labels: Mapping[str, str] | None = None) -> float:
        """Counter/gauge value, or 0.0 when absent."""
        raise NotImplementedError("TODO: implement get")

    def observe_histogram(
        self, name: str, value: float, labels: Mapping[str, str] | None = None,
        buckets: Sequence[float] = DEFAULT_BUCKETS,
    ) -> HistogramSnapshot:
        """Record an observation; returns the cumulative snapshot."""
        raise NotImplementedError("TODO: implement observe_histogram")

    def histogram(self, name: str, labels: Mapping[str, str] | None = None) -> HistogramSnapshot:
        """Snapshot for a histogram (empty snapshot when absent)."""
        raise NotImplementedError("TODO: implement histogram")

    def series_count(self) -> int:
        """Total counter + gauge + histogram series."""
        raise NotImplementedError("TODO: implement series_count")

    def exposition(self) -> str:
        """Prometheus text exposition, deterministically sorted."""
        raise NotImplementedError("TODO: implement exposition")


def counter_rate(
    samples: Sequence[tuple[float, float]], window_start: float, window_end: float
) -> float:
    """Reset-aware per-second rate over samples inside [window_start, window_end]."""
    raise NotImplementedError("TODO: implement counter_rate")


def histogram_quantile(q: float, buckets: Sequence[float], counts: Sequence[int]) -> float:
    """Prometheus-style linear interpolation over cumulative bucket counts."""
    raise NotImplementedError("TODO: implement histogram_quantile")


def sum_by_label(
    series: Sequence[tuple[Mapping[str, str], float]], label: str
) -> dict[str, float]:
    """Sum values grouped by label value (missing label groups under '')."""
    raise NotImplementedError("TODO: implement sum_by_label")
