"""Lesson 19-01: latency thresholds & perceived performance (solution)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum


class Band(str, Enum):
    INSTANT = "instant"
    FLOW = "flow"
    ATTENTION = "attention"
    EXCEEDED = "exceeded"


BAND_BUDGET_MS: dict[Band, float] = {
    Band.INSTANT: 100.0,
    Band.FLOW: 1000.0,
    Band.ATTENTION: 10000.0,
    Band.EXCEEDED: 10000.0,
}

_FEEDBACK: dict[Band, str] = {
    Band.INSTANT: "none",
    Band.FLOW: "immediate-acknowledgement",
    Band.ATTENTION: "progress-indicator",
    Band.EXCEEDED: "progress-indicator-with-deadline",
}

_DEADLINE: dict[Band, float] = {
    Band.INSTANT: 100.0,
    Band.FLOW: 100.0,
    Band.ATTENTION: 1000.0,
    Band.EXCEEDED: 1000.0,
}


def _validate_ms(value: float, name: str) -> float:
    v = float(value)
    if not math.isfinite(v) or v < 0:
        raise ValueError(f"{name} must be finite and >= 0, got {value!r}")
    return v


@dataclass(frozen=True)
class Screen:
    name: str
    actual_ms: float
    first_feedback_ms: float | None = None
    target_band: Band = Band.FLOW
    skeleton: bool = False
    optimistic: bool = False
    optimistic_safe: bool = False
    prefetched: bool = False
    prefetch_lead_ms: float = 0.0
    progress: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("screen name must be a non-empty string")
        object.__setattr__(self, "actual_ms", _validate_ms(self.actual_ms, "actual_ms"))
        if self.first_feedback_ms is not None:
            object.__setattr__(
                self, "first_feedback_ms", _validate_ms(self.first_feedback_ms, "first_feedback_ms")
            )
        object.__setattr__(
            self, "prefetch_lead_ms", _validate_ms(self.prefetch_lead_ms, "prefetch_lead_ms")
        )
        if not isinstance(self.target_band, Band):
            object.__setattr__(self, "target_band", Band(self.target_band))


@dataclass(frozen=True)
class ScreenReport:
    name: str
    actual_ms: float
    perceived_ms: float
    band: Band
    perceived_band: Band
    required_feedback: str
    feedback_deadline_ms: float
    feedback_time_ms: float
    budget_ms: float
    violations: tuple[str, ...]
    recommended_technique: str
    score: int
    passed: bool


@dataclass(frozen=True)
class AuditReport:
    reports: tuple[ScreenReport, ...]
    failing_names: tuple[str, ...]
    passed: bool


def classify_latency(ms: float) -> Band:
    v = _validate_ms(ms, "ms")
    if v <= 100.0:
        return Band.INSTANT
    if v <= 1000.0:
        return Band.FLOW
    if v <= 10000.0:
        return Band.ATTENTION
    return Band.EXCEEDED


def _as_band(band_or_ms: Band | float) -> Band:
    if isinstance(band_or_ms, Band):
        return band_or_ms
    return classify_latency(float(band_or_ms))


def required_feedback(band_or_ms: Band | float) -> str:
    return _FEEDBACK[_as_band(band_or_ms)]


def feedback_deadline_ms(band_or_ms: Band | float) -> float:
    return _DEADLINE[_as_band(band_or_ms)]


def perceived_latency_ms(screen: Screen) -> float:
    p = screen.actual_ms
    if screen.prefetched:
        p = max(0.0, p - screen.prefetch_lead_ms)
    if screen.optimistic and screen.optimistic_safe:
        p = min(p, 100.0)
    return p


def feedback_time_ms(screen: Screen) -> float:
    if (screen.optimistic and screen.optimistic_safe) or screen.skeleton:
        return 0.0
    if screen.first_feedback_ms is not None:
        return screen.first_feedback_ms
    if screen.progress:
        return 0.0
    return math.inf


def _feedback_timely(screen: Screen) -> bool:
    if screen.actual_ms <= 100.0:
        return True
    return feedback_time_ms(screen) <= feedback_deadline_ms(classify_latency(screen.actual_ms))


def check_budget(screen: Screen, budget_ms: float | None = None) -> bool:
    budget = BAND_BUDGET_MS[screen.target_band] if budget_ms is None else _validate_ms(budget_ms, "budget_ms")
    if budget_ms is not None and budget <= 0:
        raise ValueError("budget_ms must be > 0")
    return perceived_latency_ms(screen) <= budget and _feedback_timely(screen)


def recommend_for_latency(
    actual_ms: float, *, optimistic_possible: bool = False, prefetch_lead_ms: float = 0.0
) -> str:
    actual = _validate_ms(actual_ms, "actual_ms")
    lead = _validate_ms(prefetch_lead_ms, "prefetch_lead_ms")
    if actual <= 100.0:
        return "none"
    if optimistic_possible:
        return "optimistic"
    if actual <= 1000.0:
        return "skeleton"
    if lead > 0 and actual - lead <= 1000.0:
        return "prefetch"
    if lead > 0 and actual > 10000.0:
        return "prefetch"
    return "progress"


def recommend_technique(screen: Screen) -> str:
    report_passes = check_budget(screen) and not (screen.actual_ms > 10000.0 and perceived_latency_ms(screen) > 10000.0)
    if screen.actual_ms <= 100.0 or report_passes:
        return "none"
    budget = BAND_BUDGET_MS[screen.target_band]
    if screen.optimistic_safe and not screen.optimistic:
        return "optimistic"
    if not screen.skeleton and screen.actual_ms <= 1000.0:
        return "skeleton"
    if (
        not screen.prefetched
        and screen.prefetch_lead_ms > 0
        and screen.actual_ms - screen.prefetch_lead_ms <= budget
    ):
        return "prefetch"
    if not screen.progress:
        return "progress"
    if not screen.prefetched and screen.prefetch_lead_ms > 0:
        return "prefetch"
    return "progress"


def evaluate_screen(screen: Screen) -> ScreenReport:
    perceived = perceived_latency_ms(screen)
    band = classify_latency(screen.actual_ms)
    pband = classify_latency(perceived)
    budget = BAND_BUDGET_MS[screen.target_band]
    ftime = feedback_time_ms(screen)
    deadline = _DEADLINE[band]
    violations: list[str] = []
    if perceived > budget:
        violations.append("exceeds-budget")
    if perceived > 10000.0:
        violations.append("exceeds-attention-limit")
    if screen.actual_ms > 100.0:
        if math.isinf(ftime):
            violations.append("missing-feedback")
        elif ftime > deadline:
            violations.append("late-feedback")
    if screen.optimistic and not screen.optimistic_safe:
        violations.append("unsafe-optimistic")
    tup = tuple(violations)
    return ScreenReport(
        name=screen.name,
        actual_ms=screen.actual_ms,
        perceived_ms=perceived,
        band=band,
        perceived_band=pband,
        required_feedback=_FEEDBACK[band],
        feedback_deadline_ms=deadline,
        feedback_time_ms=ftime,
        budget_ms=budget,
        violations=tup,
        recommended_technique=recommend_technique(screen),
        score=max(0, 100 - 30 * len(tup)),
        passed=not tup,
    )


def audit_screens(screens: list[Screen]) -> AuditReport:
    reports = tuple(evaluate_screen(s) for s in screens)
    failing = tuple(r.name for r in reports if not r.passed)
    return AuditReport(reports=reports, failing_names=failing, passed=not failing)
