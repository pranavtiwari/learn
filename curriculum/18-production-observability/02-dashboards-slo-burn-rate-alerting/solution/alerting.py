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
    issues: list[str] = []
    seen: set[str] = set()
    red_signals: list[str] = []
    use_signals: list[str] = []
    for panel in panels:
        if not isinstance(panel.title, str) or not panel.title.strip():
            issues.append("panel with empty title")
        elif panel.title in seen:
            issues.append(f"duplicate panel title: {panel.title}")
        else:
            seen.add(panel.title)
        if panel.kind not in ("red", "use", "custom"):
            issues.append(f"panel {panel.title!r} has invalid kind {panel.kind!r}")
        if not panel.signals:
            issues.append(f"panel {panel.title!r} has no signals")
        lowered = [sig.lower() for sig in panel.signals if isinstance(sig, str)]
        if panel.kind == "red":
            red_signals.extend(lowered)
        elif panel.kind == "use":
            use_signals.extend(lowered)
    for needle in ("rate", "error", "duration"):
        if not any(needle in sig for sig in red_signals):
            issues.append(f"missing RED signal: {needle}")
    for needle in ("utilization", "saturation", "error"):
        if not any(needle in sig for sig in use_signals):
            issues.append(f"missing USE signal: {needle}")
    return issues


def red_metrics(requests: float, errors: float, durations: Sequence[float]) -> REDMetrics:
    """RED summary; zero requests yields zero rates."""
    req = _finite(requests, "requests")
    err = _finite(errors, "errors")
    if req < 0 or err < 0 or err > req:
        raise ValueError("require 0 <= errors <= requests")
    durations = [_finite(d, "duration") for d in durations]
    if any(d < 0 for d in durations):
        raise ValueError("durations must be >= 0")
    avg = sum(durations) / len(durations) if durations else 0.0
    return REDMetrics(rate=req, error_ratio=(err / req if req > 0 else 0.0), avg_duration=avg)


def use_metrics(utilization: float, saturation: float, errors: float) -> USEMetrics:
    """USE summary with range validation (utilization/saturation in [0, 1])."""
    util = _check_ratio(utilization, "utilization")
    sat = _check_ratio(saturation, "saturation")
    err = _finite(errors, "errors")
    if err < 0:
        raise ValueError("errors must be >= 0")
    return USEMetrics(utilization=util, saturation=sat, errors=err)


def burn_rate(error_ratio: float, slo_target: float) -> float:
    """error_ratio / (1 - slo_target)."""
    return _check_ratio(error_ratio) / (1.0 - _check_slo(slo_target))


def evaluate_windows(
    windows: Mapping[str, Mapping[str, float]],
    slo_target: float,
    timestamp: float = 0.0,
    rules: Sequence[BurnWindow] = DEFAULT_BURN_WINDOWS,
) -> list[Alert]:
    """Fire a rule only when both its long and short windows meet the threshold."""
    slo = _check_slo(slo_target)
    ts = _finite(timestamp, "timestamp")
    alerts: list[Alert] = []
    for rule in rules:
        pair = windows.get(rule.name)
        if pair is None:
            continue
        if "long" not in pair or "short" not in pair:
            raise ValueError(f"rule {rule.name!r} requires 'long' and 'short' ratios")
        long_burn = burn_rate(_check_ratio(pair["long"]), slo)
        short_burn = burn_rate(_check_ratio(pair["short"]), slo)
        if long_burn >= rule.threshold and short_burn >= rule.threshold:
            alerts.append(Alert(name=rule.name, severity=rule.severity, burn_rate=max(long_burn, short_burn), timestamp=ts, grouping_key=rule.name))
    alerts.sort(key=lambda a: (0 if a.severity == "page" else 1, a.name))
    return alerts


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
        at = _finite(timestamp, "timestamp")
        key = (alert.name, alert.grouping_key or alert.name)
        group = alert.grouping_key or alert.name
        attempts = [t for t in self._attempts.get(key, []) if t > at - self.flap_window_s]
        attempts.append(at)
        self._attempts[key] = attempts
        suppressed = False
        if alert.severity == "ticket" and group in self._page_at and at - self._page_at[group] < self.group_window_s:
            suppressed = True
        last = self._last_emitted.get(key)
        if last is not None and at - last < self.group_window_s:
            suppressed = True
        if len(attempts) > self.flap_threshold:
            suppressed = True
        if suppressed:
            return None
        self._last_emitted[key] = at
        if alert.severity == "page":
            self._page_at[group] = at
        return alert

    def group_alerts(self, alerts: Iterable[Alert]) -> dict[str, list[Alert]]:
        """Group alerts by grouping_key (falling back to name), targets sorted by name."""
        groups: dict[str, list[Alert]] = {}
        for alert in alerts:
            groups.setdefault(alert.grouping_key or alert.name, []).append(alert)
        for group in groups.values():
            group.sort(key=lambda a: (a.name, a.timestamp))
        return {key: groups[key] for key in sorted(groups)}
