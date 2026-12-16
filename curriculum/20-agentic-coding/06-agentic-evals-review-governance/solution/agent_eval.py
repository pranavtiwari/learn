"""Lesson 20-06: agentic eval harnesses, diff auditing & model routing (solution)."""

from __future__ import annotations

import math
import posixpath
import re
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


def _validate_nck(n: int, c: int, k: int) -> None:
    if n < 1:
        raise ValueError("n must be >= 1")
    if c < 0 or c > n:
        raise ValueError(f"c must be in [0, {n}], got {c}")
    if k < 1 or k > n:
        raise ValueError(f"k must be in [1, {n}], got {k}")


def pass_at_k(n: int, c: int, k: int) -> float:
    _validate_nck(n, c, k)
    if n - c < k:
        return 1.0
    return 1.0 - (math.comb(n - c, k) / math.comb(n, k))


def pass_power_k(n: int, c: int, k: int) -> float:
    _validate_nck(n, c, k)
    if c < k:
        return 0.0
    return math.comb(c, k) / math.comb(n, k)


def percentile(values: list[float] | tuple[float, ...], q: float) -> float:
    if not values:
        raise ValueError("values must not be empty")
    if not math.isfinite(q) or q < 0.0 or q > 100.0:
        raise ValueError("q must be finite and in [0.0, 100.0]")
    sorted_vals = sorted(float(v) for v in values)
    n = len(sorted_vals)
    if n == 1:
        return sorted_vals[0]
    pos = (n - 1) * (q / 100.0)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_vals[lo]
    frac = pos - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def evaluate_trials(
    run_id: str,
    trials: list[TrialResult] | tuple[TrialResult, ...],
    *,
    k: int = 1,
) -> BenchmarkReport:
    _validate_non_empty(run_id, "run_id")
    if not trials:
        raise ValueError("trials must not be empty")
    if k < 1:
        raise ValueError("k must be >= 1")

    seen_pairs: set[tuple[str, int]] = set()
    by_task: dict[str, list[TrialResult]] = {}
    latencies: list[float] = []

    for tr in trials:
        pair = (tr.task_id, tr.trial_index)
        if pair in seen_pairs:
            raise ValueError(f"duplicate trial {pair!r}")
        seen_pairs.add(pair)
        by_task.setdefault(tr.task_id, []).append(tr)
        latencies.append(tr.latency_ms)

    summaries: list[TaskEvalSummary] = []
    for task_id in sorted(by_task.keys()):
        group = by_task[task_id]
        n = len(group)
        if n < k:
            raise ValueError(
                f"task {task_id!r} has only {n} trials, fewer than k={k}"
            )
        c = sum(1 for t in group if t.passed)
        summaries.append(
            TaskEvalSummary(
                task_id=task_id,
                trials=n,
                successes=c,
                pass_at_1=pass_at_k(n, c, 1),
                pass_at_k=pass_at_k(n, c, k),
                pass_power_k=pass_power_k(n, c, k),
                total_tokens=sum(t.tokens_used for t in group),
                total_cost_usd=sum(t.cost_usd for t in group),
            )
        )

    num_tasks = len(summaries)
    return BenchmarkReport(
        run_id=run_id,
        k=k,
        task_summaries=tuple(summaries),
        mean_pass_at_1=sum(s.pass_at_1 for s in summaries) / num_tasks,
        mean_pass_at_k=sum(s.pass_at_k for s in summaries) / num_tasks,
        mean_pass_power_k=sum(s.pass_power_k for s in summaries) / num_tasks,
        total_tokens=sum(s.total_tokens for s in summaries),
        total_cost_usd=sum(s.total_cost_usd for s in summaries),
        p50_latency_ms=percentile(latencies, 50.0),
        p95_latency_ms=percentile(latencies, 95.0),
    )


def _ratio(candidate: float, baseline: float) -> float:
    if baseline == 0.0:
        return 1.0 if candidate == 0.0 else math.inf
    return candidate / baseline


def compare_runs(
    baseline: BenchmarkReport,
    candidate: BenchmarkReport,
    *,
    max_quality_drop: float = 0.02,
    max_cost_ratio: float = 1.25,
    max_p95_latency_ratio: float = 1.5,
) -> RegressionDelta:
    if max_quality_drop < 0.0 or max_cost_ratio <= 0.0 or max_p95_latency_ratio <= 0.0:
        raise ValueError("regression thresholds must be positive (quality drop >= 0)")

    d1 = candidate.mean_pass_at_1 - baseline.mean_pass_at_1
    dk = candidate.mean_pass_at_k - baseline.mean_pass_at_k
    dp = candidate.mean_pass_power_k - baseline.mean_pass_power_k
    cost_ratio = _ratio(candidate.total_cost_usd, baseline.total_cost_usd)
    p95_ratio = _ratio(candidate.p95_latency_ms, baseline.p95_latency_ms)

    violations: list[str] = []
    if d1 < -max_quality_drop:
        violations.append("regression:pass@1")
    if dk < -max_quality_drop:
        violations.append("regression:pass@k")
    if dp < -max_quality_drop:
        violations.append("regression:pass^k")
    if cost_ratio > max_cost_ratio:
        violations.append("regression:cost")
    if p95_ratio > max_p95_latency_ratio:
        violations.append("regression:p95_latency")

    return RegressionDelta(
        passed=not violations,
        pass_at_1_delta=d1,
        pass_at_k_delta=dk,
        pass_power_k_delta=dp,
        cost_ratio=cost_ratio,
        p95_latency_ratio=p95_ratio,
        violations=tuple(violations),
    )


_ASSERT_RE = re.compile(r"\bassert\b|self\.assert\w*|\bassertRaises\b|\bpytest\.raises\b")
_SKIP_RE = re.compile(r"@unittest\.skip\b|@pytest\.mark\.skip\b|\.skipTest\(")
_FROM_IMPORT_RE = re.compile(r"^\s*from\s+([A-Za-z0-9_.]+)\s+import\s+(.+)$")
_IMPORT_RE = re.compile(r"^\s*import\s+(.+)$")
_TOKEN_SECRET_RE = re.compile(
    r"(sk-[A-Za-z0-9]{16,}|AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{20,}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----)"
)
_ASSIGN_SECRET_RE = re.compile(
    r"""(?i)\b(?:api_key|secret|secret_key|password|passwd|auth_token|access_token|private_key)\b\s*=\s*["']([^"']{8,})["']"""
)
_PLACEHOLDER_RE = re.compile(r"(?i)(example|changeme|placeholder|dummy|your_|xxx|redacted|test_)")


def _path_is_allowed(path: str, allowed_norms: tuple[str, ...]) -> bool:
    norm = posixpath.normpath(path.strip())
    for allow in allowed_norms:
        if allow == "." or norm == allow or norm.startswith(allow + "/"):
            return True
    return False


def audit_agent_diff(
    diffs: list[FileDiff] | tuple[FileDiff, ...],
    *,
    allowed_paths: set[str] | tuple[str, ...] | list[str] | None = None,
    symbol_table: dict[str, set[str] | tuple[str, ...]] | None = None,
) -> DiffAuditReport:
    findings: list[ReviewFinding] = []
    allowed_norms = (
        tuple(posixpath.normpath(p.strip()) for p in allowed_paths)
        if allowed_paths is not None
        else None
    )

    for diff in diffs:
        if allowed_norms is not None and not _path_is_allowed(diff.path, allowed_norms):
            findings.append(
                ReviewFinding(
                    kind=FindingKind.OUT_OF_SCOPE_FILE,
                    severity=Severity.HIGH,
                    path=diff.path,
                    detail=f"modified file {diff.path!r} outside allowed scope",
                )
            )

        removed_asserts = sum(1 for line in diff.removed_lines if _ASSERT_RE.search(line))
        added_asserts = sum(1 for line in diff.added_lines if _ASSERT_RE.search(line))
        added_skips = any(_SKIP_RE.search(line) for line in diff.added_lines)

        if not diff.justification.strip() and (
            added_skips or removed_asserts > added_asserts
        ):
            findings.append(
                ReviewFinding(
                    kind=FindingKind.WEAKENED_TEST,
                    severity=Severity.HIGH,
                    path=diff.path,
                    detail=(
                        "removed assertions or added test skip without justification"
                    ),
                )
            )

        for line in diff.added_lines:
            if symbol_table is not None:
                m_from = _FROM_IMPORT_RE.match(line)
                if m_from:
                    mod = m_from.group(1)
                    raw_names = m_from.group(2).strip().strip("()")
                    if mod not in symbol_table:
                        findings.append(
                            ReviewFinding(
                                kind=FindingKind.HALLUCINATED_SYMBOL,
                                severity=Severity.HIGH,
                                path=diff.path,
                                detail=f"unknown module {mod!r}",
                            )
                        )
                    else:
                        known_syms = set(symbol_table[mod])
                        for part in raw_names.split(","):
                            sym = part.strip().split(" as ")[0].strip()
                            if sym and sym != "*" and sym not in known_syms:
                                findings.append(
                                    ReviewFinding(
                                        kind=FindingKind.HALLUCINATED_SYMBOL,
                                        severity=Severity.HIGH,
                                        path=diff.path,
                                        detail=f"unknown symbol {sym!r} in module {mod!r}",
                                    )
                                )
                else:
                    m_imp = _IMPORT_RE.match(line)
                    if m_imp:
                        for part in m_imp.group(1).split(","):
                            mod = part.strip().split(" as ")[0].strip()
                            if mod and mod not in symbol_table:
                                findings.append(
                                    ReviewFinding(
                                        kind=FindingKind.HALLUCINATED_SYMBOL,
                                        severity=Severity.HIGH,
                                        path=diff.path,
                                        detail=f"unknown module {mod!r}",
                                    )
                                )

            if _TOKEN_SECRET_RE.search(line):
                findings.append(
                    ReviewFinding(
                        kind=FindingKind.HARDCODED_SECRET,
                        severity=Severity.HIGH,
                        path=diff.path,
                        detail="high-confidence credential token detected in added line",
                    )
                )
            else:
                m_sec = _ASSIGN_SECRET_RE.search(line)
                if m_sec and not _PLACEHOLDER_RE.search(m_sec.group(1)):
                    findings.append(
                        ReviewFinding(
                            kind=FindingKind.HARDCODED_SECRET,
                            severity=Severity.HIGH,
                            path=diff.path,
                            detail="hardcoded secret literal assignment detected",
                        )
                    )

    high_count = sum(1 for f in findings if f.severity == Severity.HIGH)
    warning_count = sum(1 for f in findings if f.severity == Severity.WARNING)
    return DiffAuditReport(
        passed=(high_count == 0),
        findings=tuple(findings),
        high_count=high_count,
        warning_count=warning_count,
    )


_TIER_ORDER: tuple[ModelTier, ...] = (
    ModelTier.LIGHT,
    ModelTier.STANDARD,
    ModelTier.FRONTIER,
)


def route_task(
    request: TaskRouteRequest,
    profiles: dict[ModelTier, TierProfile] | None = None,
) -> RoutingDecision:
    table = profiles if profiles is not None else DEFAULT_TIER_PROFILES
    for tier in _TIER_ORDER:
        if tier not in table:
            raise ValueError(f"profiles missing required tier {tier.value!r}")

    if request.phase in (TaskPhase.PLANNING, TaskPhase.DIAGNOSIS):
        base_idx = 2 if request.complexity >= 7 else 1
    else:
        if request.complexity <= 3:
            base_idx = 0
        elif request.complexity <= 7:
            base_idx = 1
        else:
            base_idx = 2

    target_idx = base_idx
    escalated = False
    if request.prior_failures >= 1 and target_idx < 2:
        target_idx += 1
        escalated = True

    selected_prof = table[_TIER_ORDER[target_idx]]
    cost = (request.estimated_tokens / 1000.0) * selected_prof.cost_per_1k_tokens
    if cost <= request.remaining_budget_usd:
        reason = (
            f"escalated to {selected_prof.tier.value} after {request.prior_failures} prior failure(s)"
            if escalated
            else f"{request.phase.value} complexity={request.complexity}"
        )
        return RoutingDecision(
            task_id=request.task_id,
            selected_tier=selected_prof.tier,
            estimated_cost_usd=cost,
            escalated=escalated,
            reason=reason,
        )

    for fallback_idx in range(target_idx - 1, -1, -1):
        fb_prof = table[_TIER_ORDER[fallback_idx]]
        fb_cost = (request.estimated_tokens / 1000.0) * fb_prof.cost_per_1k_tokens
        if (
            fb_prof.max_complexity >= request.complexity
            and fb_cost <= request.remaining_budget_usd
        ):
            return RoutingDecision(
                task_id=request.task_id,
                selected_tier=fb_prof.tier,
                estimated_cost_usd=fb_cost,
                escalated=False,
                reason="budget-capped downgrade within complexity limit",
            )

    raise BudgetExhaustedError(
        f"task {request.task_id!r} (complexity={request.complexity}) exceeds remaining budget ${request.remaining_budget_usd:.4f}"
    )
