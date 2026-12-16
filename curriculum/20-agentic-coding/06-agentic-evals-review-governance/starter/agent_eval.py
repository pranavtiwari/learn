"""Lesson 20-06: agentic eval harnesses, diff auditing & model routing (starter).

Implement pass_at_k, pass_power_k, percentile, evaluate_trials, compare_runs,
audit_agent_diff, and route_task per README section 2. Dataclasses, enums,
BudgetExhaustedError, and DEFAULT_TIER_PROFILES are provided.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum


class Severity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    HIGH = "high"


class FindingKind(str, Enum):
    WEAKENED_TEST = "weakened-test"
    HALLUCINATED_SYMBOL = "hallucinated-symbol"
    HARDCODED_SECRET = "hardcoded-secret"
    OUT_OF_SCOPE_FILE = "out-of-scope-file"


class ModelTier(str, Enum):
    LIGHT = "light"
    STANDARD = "standard"
    FRONTIER = "frontier"


class TaskPhase(str, Enum):
    PLANNING = "planning"
    DIAGNOSIS = "diagnosis"
    EXECUTION = "execution"
    VERIFICATION = "verification"


class BudgetExhaustedError(RuntimeError):
    """Raised when no capable model tier fits within remaining run budget."""


def _validate_non_empty(value: str, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    return value


@dataclass(frozen=True)
class TrialResult:
    task_id: str
    trial_index: int
    passed: bool
    tokens_used: int
    cost_usd: float
    latency_ms: float

    def __post_init__(self) -> None:
        _validate_non_empty(self.task_id, "task_id")
        if self.trial_index < 0:
            raise ValueError("trial_index must be >= 0")
        if self.tokens_used < 0:
            raise ValueError("tokens_used must be >= 0")
        if not math.isfinite(self.cost_usd) or self.cost_usd < 0.0:
            raise ValueError("cost_usd must be finite and >= 0.0")
        if not math.isfinite(self.latency_ms) or self.latency_ms < 0.0:
            raise ValueError("latency_ms must be finite and >= 0.0")


@dataclass(frozen=True)
class TaskEvalSummary:
    task_id: str
    trials: int
    successes: int
    pass_at_1: float
    pass_at_k: float
    pass_power_k: float
    total_tokens: int
    total_cost_usd: float


@dataclass(frozen=True)
class BenchmarkReport:
    run_id: str
    k: int
    task_summaries: tuple[TaskEvalSummary, ...]
    mean_pass_at_1: float
    mean_pass_at_k: float
    mean_pass_power_k: float
    total_tokens: int
    total_cost_usd: float
    p50_latency_ms: float
    p95_latency_ms: float


@dataclass(frozen=True)
class RegressionDelta:
    passed: bool
    pass_at_1_delta: float
    pass_at_k_delta: float
    pass_power_k_delta: float
    cost_ratio: float
    p95_latency_ratio: float
    violations: tuple[str, ...]


@dataclass(frozen=True)
class FileDiff:
    path: str
    removed_lines: tuple[str, ...] = ()
    added_lines: tuple[str, ...] = ()
    justification: str = ""

    def __post_init__(self) -> None:
        _validate_non_empty(self.path, "path")
        object.__setattr__(self, "removed_lines", tuple(self.removed_lines))
        object.__setattr__(self, "added_lines", tuple(self.added_lines))


@dataclass(frozen=True)
class ReviewFinding:
    kind: FindingKind
    severity: Severity
    path: str
    detail: str


@dataclass(frozen=True)
class DiffAuditReport:
    passed: bool
    findings: tuple[ReviewFinding, ...]
    high_count: int
    warning_count: int


@dataclass(frozen=True)
class TierProfile:
    tier: ModelTier
    cost_per_1k_tokens: float
    max_complexity: int
    min_reliability: float


DEFAULT_TIER_PROFILES: dict[ModelTier, TierProfile] = {
    ModelTier.LIGHT: TierProfile(ModelTier.LIGHT, 0.0005, 3, 0.85),
    ModelTier.STANDARD: TierProfile(ModelTier.STANDARD, 0.003, 7, 0.92),
    ModelTier.FRONTIER: TierProfile(ModelTier.FRONTIER, 0.015, 10, 0.97),
}


@dataclass(frozen=True)
class TaskRouteRequest:
    task_id: str
    phase: TaskPhase
    complexity: int
    estimated_tokens: int
    remaining_budget_usd: float
    prior_failures: int = 0

    def __post_init__(self) -> None:
        _validate_non_empty(self.task_id, "task_id")
        if not isinstance(self.phase, TaskPhase):
            object.__setattr__(self, "phase", TaskPhase(self.phase))
        if not (1 <= self.complexity <= 10):
            raise ValueError("complexity must be in [1, 10]")
        if self.estimated_tokens <= 0:
            raise ValueError("estimated_tokens must be positive")
        if not math.isfinite(self.remaining_budget_usd) or self.remaining_budget_usd < 0.0:
            raise ValueError("remaining_budget_usd must be finite and >= 0.0")
        if self.prior_failures < 0:
            raise ValueError("prior_failures must be >= 0")


@dataclass(frozen=True)
class RoutingDecision:
    task_id: str
    selected_tier: ModelTier
    estimated_cost_usd: float
    escalated: bool
    reason: str


def pass_at_k(n: int, c: int, k: int) -> float:
    raise NotImplementedError("TODO: implement pass_at_k")


def pass_power_k(n: int, c: int, k: int) -> float:
    raise NotImplementedError("TODO: implement pass_power_k")


def percentile(values: list[float] | tuple[float, ...], q: float) -> float:
    raise NotImplementedError("TODO: implement percentile")


def evaluate_trials(
    run_id: str,
    trials: list[TrialResult] | tuple[TrialResult, ...],
    *,
    k: int = 1,
) -> BenchmarkReport:
    raise NotImplementedError("TODO: implement evaluate_trials")


def compare_runs(
    baseline: BenchmarkReport,
    candidate: BenchmarkReport,
    *,
    max_quality_drop: float = 0.02,
    max_cost_ratio: float = 1.25,
    max_p95_latency_ratio: float = 1.5,
) -> RegressionDelta:
    raise NotImplementedError("TODO: implement compare_runs")


def audit_agent_diff(
    diffs: list[FileDiff] | tuple[FileDiff, ...],
    *,
    allowed_paths: set[str] | tuple[str, ...] | list[str] | None = None,
    symbol_table: dict[str, set[str] | tuple[str, ...]] | None = None,
) -> DiffAuditReport:
    raise NotImplementedError("TODO: implement audit_agent_diff")


def route_task(
    request: TaskRouteRequest,
    profiles: dict[ModelTier, TierProfile] | None = None,
) -> RoutingDecision:
    raise NotImplementedError("TODO: implement route_task")
