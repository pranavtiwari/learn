"""Lesson 18-02: RED/USE dashboards and multi-window SLO burn-rate alerting (starter)."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Iterable, Mapping, Sequence


def _finite(value: object, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise ValueError(f"{what} must be a finite number")
    return float(value)


def _check_slo(slo_target: float) -> float:
    value = _finite(slo_target, "slo_target")
    if not (0.0 < value < 1.0):
        raise ValueError("slo_target must be in (0, 1)")
    return value


def _check_ratio(ratio: float, what: str = "error_ratio") -> float:
    value = _finite(ratio, what)
    if not (0.0 <= value <= 1.0):
        raise ValueError(f"{what} must be in [0, 1]")
    return value


@dataclass(frozen=True)
class Panel:
    """One dashboard panel: kind is 'red', 'use', or 'custom'."""

    title: str
    kind: str
    signals: tuple[str, ...] = ()


@dataclass(frozen=True)
class REDMetrics:
    rate: float
    error_ratio: float
    avg_duration: float


@dataclass(frozen=True)
class USEMetrics:
    utilization: float
    saturation: float
    errors: float


@dataclass(frozen=True)
class BurnWindow:
    name: str
    long_window_s: float
    short_window_s: float
    threshold: float
    severity: str  # "page" or "ticket"

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("rule name must be non-empty")
        if _finite(self.long_window_s, "long_window_s") <= 0 or _finite(self.short_window_s, "short_window_s") <= 0:
            raise ValueError("windows must be positive")
        if _finite(self.threshold, "threshold") <= 0:
            raise ValueError("threshold must be positive")
        if self.severity not in ("page", "ticket"):
            raise ValueError('severity must be "page" or "ticket"')


DEFAULT_BURN_WINDOWS: tuple[BurnWindow, ...] = (
    BurnWindow("fast-burn", 3600.0, 300.0, 14.4, "page"),
    BurnWindow("slow-burn", 21600.0, 1800.0, 6.0, "ticket"),
    BurnWindow("budget-leak", 86400.0, 7200.0, 3.0, "ticket"),
)


@dataclass(frozen=True)
class Alert:
    name: str
    severity: str
    burn_rate: float
    timestamp: float
    grouping_key: str = ""

    def __post_init__(self) -> None:
        if self.severity not in ("page", "ticket"):
            raise ValueError('severity must be "page" or "ticket"')
        _finite(self.burn_rate, "burn_rate")
        _finite(self.timestamp, "timestamp")


def validate_dashboard(panels: Sequence[Panel]) -> list[str]:
    """Return deterministic issue strings; empty list means valid."""
    raise NotImplementedError("TODO: implement validate_dashboard")


def red_metrics(requests: float, errors: float, durations: Sequence[float]) -> REDMetrics:
    """RED summary; zero requests yields zero rates."""
    raise NotImplementedError("TODO: implement red_metrics")


def use_metrics(utilization: float, saturation: float, errors: float) -> USEMetrics:
    """USE summary with range validation (utilization/saturation in [0, 1])."""
    raise NotImplementedError("TODO: implement use_metrics")


def burn_rate(error_ratio: float, slo_target: float) -> float:
    """error_ratio / (1 - slo_target)."""
    raise NotImplementedError("TODO: implement burn_rate")


def evaluate_windows(
    windows: Mapping[str, Mapping[str, float]],
    slo_target: float,
    timestamp: float = 0.0,
    rules: Sequence[BurnWindow] = DEFAULT_BURN_WINDOWS,
) -> list[Alert]:
    """Fire a rule only when both its long and short windows meet the threshold."""
    raise NotImplementedError("TODO: implement evaluate_windows")


class AlertManager:
    """Grouping, duplicate suppression, page-inhibits-ticket, and flap suppression."""

    def __init__(
        self, group_window_s: float = 300.0, flap_threshold: int = 3, flap_window_s: float = 600.0
    ) -> None:
        if _finite(group_window_s, "group_window_s") < 0 or _finite(flap_window_s, "flap_window_s") < 0:
            raise ValueError("windows must be >= 0")
        if isinstance(flap_threshold, bool) or not isinstance(flap_threshold, int) or flap_threshold < 1:
            raise ValueError("flap_threshold must be a positive int")
        self.group_window_s = float(group_window_s)
        self.flap_threshold = flap_threshold
        self.flap_window_s = float(flap_window_s)
        self._last_emitted: dict[tuple[str, str], float] = {}
        self._attempts: dict[tuple[str, str], list[float]] = {}
        self._page_at: dict[str, float] = {}

    def notify(self, alert: Alert, timestamp: float) -> Alert | None:
        """Return the alert if it should be sent now, else None (suppressed)."""
        raise NotImplementedError("TODO: implement AlertManager.notify")

    def group_alerts(self, alerts: Iterable[Alert]) -> dict[str, list[Alert]]:
        """Group alerts by grouping_key (falling back to name), targets sorted by name."""
        raise NotImplementedError("TODO: implement AlertManager.group_alerts")
