"""Lesson 19-01: latency thresholds & perceived performance (starter).

Implement classify_latency, required_feedback, feedback_deadline_ms,
perceived_latency_ms, feedback_time_ms, check_budget,
recommend_for_latency, recommend_technique, evaluate_screen and
audit_screens per README section 2. Dataclasses/enums are provided.
"""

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
    raise NotImplementedError("TODO: implement classify_latency")


def required_feedback(band_or_ms: Band | float) -> str:
    raise NotImplementedError("TODO: implement required_feedback")


def feedback_deadline_ms(band_or_ms: Band | float) -> float:
    raise NotImplementedError("TODO: implement feedback_deadline_ms")


def perceived_latency_ms(screen: Screen) -> float:
    raise NotImplementedError("TODO: implement perceived_latency_ms")


def feedback_time_ms(screen: Screen) -> float:
    raise NotImplementedError("TODO: implement feedback_time_ms")


def check_budget(screen: Screen, budget_ms: float | None = None) -> bool:
    raise NotImplementedError("TODO: implement check_budget")


def recommend_for_latency(
    actual_ms: float, *, optimistic_possible: bool = False, prefetch_lead_ms: float = 0.0
) -> str:
    raise NotImplementedError("TODO: implement recommend_for_latency")


def recommend_technique(screen: Screen) -> str:
    raise NotImplementedError("TODO: implement recommend_technique")


def evaluate_screen(screen: Screen) -> ScreenReport:
    raise NotImplementedError("TODO: implement evaluate_screen")


def audit_screens(screens: list[Screen]) -> AuditReport:
    raise NotImplementedError("TODO: implement audit_screens")
