"""Lesson 19-06: usability instrumentation & statistical evaluation (starter).

Implement compute_funnel, compute_task_times, detect_struggles,
compare_variants, required_sample_size, and evaluate_experiment per README
section 2. Dataclasses and enums are provided.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum


class EventType(str, Enum):
    STEP = "step"
    CLICK = "click"
    NAVIGATE = "navigate"
    TASK_START = "task_start"
    TASK_COMPLETE = "task_complete"
    TASK_ABANDON = "task_abandon"


class StruggleType(str, Enum):
    RAGE_CLICK = "rage_click"
    DEAD_CLICK = "dead_click"
    BACKTRACKING = "backtracking"


@dataclass(frozen=True)
class InteractionEvent:
    session_id: str
    timestamp_ms: float
    event_type: EventType
    target_id: str = ""
    screen: str = ""
    interactive: bool = True
    step_name: str | None = None
    variant: str = "control"

    def __post_init__(self) -> None:
        if not isinstance(self.session_id, str) or not self.session_id.strip():
            raise ValueError("session_id must be a non-empty string")
        ts = float(self.timestamp_ms)
        if not math.isfinite(ts) or ts < 0.0:
            raise ValueError(f"timestamp_ms must be finite and >= 0, got {self.timestamp_ms!r}")
        object.__setattr__(self, "timestamp_ms", ts)
        if not isinstance(self.event_type, EventType):
            object.__setattr__(self, "event_type", EventType(self.event_type))


@dataclass(frozen=True)
class FunnelStepReport:
    step_name: str
    entered: int
    dropped_off: int
    conversion_rate: float
    step_retention_rate: float
    drop_off_rate: float


@dataclass(frozen=True)
class FunnelReport:
    steps: tuple[FunnelStepReport, ...]
    total_sessions: int
    completed_sessions: int
    overall_conversion: float


@dataclass(frozen=True)
class TaskTimeStats:
    completed_count: int
    abandoned_count: int
    completion_rate: float
    median_ms: float | None
    p95_ms: float | None
    mean_ms: float | None


@dataclass(frozen=True)
class StruggleSignal:
    session_id: str
    kind: StruggleType
    target_id: str
    timestamp_ms: float
    count: int


@dataclass(frozen=True)
class ABComparisonReport:
    control_n: int
    treatment_n: int
    control_mean: float
    treatment_mean: float
    diff_mean: float
    ci_low: float
    ci_high: float
    t_stat: float
    df: float
    p_value: float
    significant: bool
    observed_power: float
    underpowered: bool


@dataclass(frozen=True)
class VariantSummary:
    variant: str
    funnel: FunnelReport
    task_times: TaskTimeStats
    struggles: tuple[StruggleSignal, ...]


@dataclass(frozen=True)
class ExperimentReport:
    control: VariantSummary
    treatment: VariantSummary
    task_time_comparison: ABComparisonReport


def compute_funnel(
    events: list[InteractionEvent], steps: list[str] | tuple[str, ...]
) -> FunnelReport:
    raise NotImplementedError("TODO: implement compute_funnel")


def compute_task_times(events: list[InteractionEvent]) -> TaskTimeStats:
    raise NotImplementedError("TODO: implement compute_task_times")


def detect_struggles(
    events: list[InteractionEvent],
    *,
    rage_min_clicks: int = 3,
    rage_window_ms: float = 1000.0,
    backtrack_min_cycles: int = 2,
    backtrack_window_ms: float = 30000.0,
) -> tuple[StruggleSignal, ...]:
    raise NotImplementedError("TODO: implement detect_struggles")


def compare_variants(
    control: list[float],
    treatment: list[float],
    *,
    alpha: float = 0.05,
    target_power: float = 0.80,
) -> ABComparisonReport:
    raise NotImplementedError("TODO: implement compare_variants")


def required_sample_size(
    mde: float,
    std_dev: float,
    *,
    alpha: float = 0.05,
    power: float = 0.80,
) -> int:
    raise NotImplementedError("TODO: implement required_sample_size")


def evaluate_experiment(
    events: list[InteractionEvent],
    funnel_steps: list[str] | tuple[str, ...],
    *,
    control_variant: str = "control",
    treatment_variant: str = "treatment",
    alpha: float = 0.05,
    target_power: float = 0.80,
) -> ExperimentReport:
    raise NotImplementedError("TODO: implement evaluate_experiment")
