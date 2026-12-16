"""Lesson 19-06: usability instrumentation & statistical evaluation (solution)."""

from __future__ import annotations

import math
from collections import defaultdict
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
            raise ValueError(
                f"timestamp_ms must be finite and >= 0, got {self.timestamp_ms!r}"
            )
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


def _group_sessions(events: list[InteractionEvent]) -> dict[str, list[InteractionEvent]]:
    grouped: dict[str, list[InteractionEvent]] = defaultdict(list)
    for ev in events:
        grouped[ev.session_id].append(ev)
    for evs in grouped.values():
        evs.sort(key=lambda e: e.timestamp_ms)
    return grouped


def _percentile(sorted_vals: list[float], q: float) -> float:
    n = len(sorted_vals)
    if n == 1:
        return sorted_vals[0]
    pos = (n - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_vals[lo]
    frac = pos - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def compute_funnel(
    events: list[InteractionEvent], steps: list[str] | tuple[str, ...]
) -> FunnelReport:
    step_list = tuple(steps)
    if not step_list:
        raise ValueError("steps must not be empty")
    sessions = _group_sessions(events)
    counts = [0] * len(step_list)

    for evs in sessions.values():
        idx = 0
        for ev in evs:
            if ev.event_type == EventType.STEP and ev.step_name == step_list[idx]:
                counts[idx] += 1
                idx += 1
                if idx == len(step_list):
                    break

    first_entered = counts[0]
    step_reports: list[FunnelStepReport] = []
    for i, name in enumerate(step_list):
        entered = counts[i]
        if i == 0:
            dropped = 0
            retention = 1.0 if entered > 0 else 0.0
            drop_rate = 0.0
        else:
            prev = counts[i - 1]
            dropped = prev - entered
            retention = entered / prev if prev > 0 else 0.0
            drop_rate = 1.0 - retention if prev > 0 else 0.0
        conv = entered / first_entered if first_entered > 0 else 0.0
        step_reports.append(
            FunnelStepReport(
                step_name=name,
                entered=entered,
                dropped_off=dropped,
                conversion_rate=conv,
                step_retention_rate=retention,
                drop_off_rate=drop_rate,
            )
        )

    completed = counts[-1]
    overall = completed / first_entered if first_entered > 0 else 0.0
    return FunnelReport(
        steps=tuple(step_reports),
        total_sessions=first_entered,
        completed_sessions=completed,
        overall_conversion=overall,
    )


def _extract_task_durations(events: list[InteractionEvent]) -> tuple[list[float], int]:
    sessions = _group_sessions(events)
    durations: list[float] = []
    abandoned = 0

    for evs in sessions.values():
        active_start: float | None = None
        for ev in evs:
            if ev.event_type == EventType.TASK_START:
                if active_start is None:
                    active_start = ev.timestamp_ms
            elif ev.event_type == EventType.TASK_COMPLETE and active_start is not None:
                durations.append(ev.timestamp_ms - active_start)
                active_start = None
            elif ev.event_type == EventType.TASK_ABANDON and active_start is not None:
                abandoned += 1
                active_start = None

    return durations, abandoned


def compute_task_times(events: list[InteractionEvent]) -> TaskTimeStats:
    durations, abandoned = _extract_task_durations(events)
    completed = len(durations)
    total_attempts = completed + abandoned
    completion_rate = completed / total_attempts if total_attempts > 0 else 0.0
    if not durations:
        return TaskTimeStats(
            completed_count=0,
            abandoned_count=abandoned,
            completion_rate=completion_rate,
            median_ms=None,
            p95_ms=None,
            mean_ms=None,
        )
    durations.sort()
    return TaskTimeStats(
        completed_count=completed,
        abandoned_count=abandoned,
        completion_rate=completion_rate,
        median_ms=_percentile(durations, 0.5),
        p95_ms=_percentile(durations, 0.95),
        mean_ms=sum(durations) / completed,
    )


def detect_struggles(
    events: list[InteractionEvent],
    *,
    rage_min_clicks: int = 3,
    rage_window_ms: float = 1000.0,
    backtrack_min_cycles: int = 2,
    backtrack_window_ms: float = 30000.0,
) -> tuple[StruggleSignal, ...]:
    if rage_min_clicks < 2:
        raise ValueError("rage_min_clicks must be >= 2")
    if rage_window_ms <= 0 or backtrack_window_ms <= 0:
        raise ValueError("windows must be > 0")
    if backtrack_min_cycles < 1:
        raise ValueError("backtrack_min_cycles must be >= 1")

    sessions = _group_sessions(events)
    signals: list[StruggleSignal] = []

    for session_id, evs in sessions.items():
        # 1. Dead-element clicks
        for ev in evs:
            if ev.event_type == EventType.CLICK and not ev.interactive:
                signals.append(
                    StruggleSignal(
                        session_id=session_id,
                        kind=StruggleType.DEAD_CLICK,
                        target_id=ev.target_id,
                        timestamp_ms=ev.timestamp_ms,
                        count=1,
                    )
                )

        # 2. Rage clicks per target within sliding window (coalesced per burst)
        clicks_by_target: dict[str, list[float]] = defaultdict(list)
        for ev in evs:
            if ev.event_type == EventType.CLICK and ev.target_id:
                clicks_by_target[ev.target_id].append(ev.timestamp_ms)

        for target_id, times in clicks_by_target.items():
            n = len(times)
            i = 0
            while i < n:
                j = i
                while j + 1 < n and times[j + 1] - times[i] <= rage_window_ms:
                    j += 1
                burst_len = j - i + 1
                if burst_len >= rage_min_clicks:
                    # Extend burst while consecutive clicks arrive rapidly.
                    while j + 1 < n and times[j + 1] - times[j] <= rage_window_ms / 2.0:
                        j += 1
                    signals.append(
                        StruggleSignal(
                            session_id=session_id,
                            kind=StruggleType.RAGE_CLICK,
                            target_id=target_id,
                            timestamp_ms=times[i],
                            count=j - i + 1,
                        )
                    )
                    i = j + 1
                else:
                    i += 1

        # 3. Backtracking / pogo-sticking on NAVIGATE events
        navs: list[tuple[str, float]] = []
        for ev in evs:
            if ev.event_type == EventType.NAVIGATE and ev.screen:
                if not navs or navs[-1][0] != ev.screen:
                    navs.append((ev.screen, ev.timestamp_ms))

        # Detect repeated A -> B -> A cycles within backtrack_window_ms.
        cycle_timestamps: list[tuple[str, float]] = []
        for k in range(2, len(navs)):
            prev2_screen, prev2_ts = navs[k - 2]
            prev1_screen, _ = navs[k - 1]
            curr_screen, curr_ts = navs[k]
            if (
                curr_screen == prev2_screen
                and curr_screen != prev1_screen
                and curr_ts - prev2_ts <= backtrack_window_ms
            ):
                cycle_timestamps.append((curr_screen, curr_ts))

        # Coalesce cycles within backtrack_window_ms and require >= backtrack_min_cycles.
        idx = 0
        while idx < len(cycle_timestamps):
            anchor_screen, start_ts = cycle_timestamps[idx]
            end = idx
            while (
                end + 1 < len(cycle_timestamps)
                and cycle_timestamps[end + 1][1] - start_ts <= backtrack_window_ms
            ):
                end += 1
            cycles = end - idx + 1
            if cycles >= backtrack_min_cycles:
                signals.append(
                    StruggleSignal(
                        session_id=session_id,
                        kind=StruggleType.BACKTRACKING,
                        target_id=anchor_screen,
                        timestamp_ms=start_ts,
                        count=cycles,
                    )
                )
                idx = end + 1
            else:
                idx += 1

    signals.sort(key=lambda s: (s.timestamp_ms, s.session_id, s.kind.value))
    return tuple(signals)


# --- Pure-stdlib statistical helpers ---


def _norm_cdf(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def _norm_ppf(p: float) -> float:
    lo, hi = -10.0, 10.0
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if _norm_cdf(mid) < p:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _betacf(a: float, b: float, x: float) -> float:
    max_iter = 200
    eps = 3.0e-12
    fpmin = 1.0e-30
    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d
    for m in range(1, max_iter + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def _betainc(a: float, b: float, x: float) -> float:
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(
        math.lgamma(a + b)
        - math.lgamma(a)
        - math.lgamma(b)
        + a * math.log(x)
        + b * math.log(1.0 - x)
    )
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def _student_t_two_sided_p(t_abs: float, df: float) -> float:
    if t_abs == 0.0:
        return 1.0
    if math.isinf(t_abs):
        return 0.0
    x = df / (df + t_abs * t_abs)
    return min(1.0, max(0.0, _betainc(df / 2.0, 0.5, x)))


def _student_t_crit(df: float, alpha: float) -> float:
    lo = 0.0
    hi = 2.0
    while _student_t_two_sided_p(hi, df) > alpha:
        hi *= 2.0
        if hi > 1e6:
            break
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if _student_t_two_sided_p(mid, df) > alpha:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _sample_mean_var(values: list[float], label: str) -> tuple[float, float]:
    if len(values) < 2:
        raise ValueError(f"{label} requires at least 2 observations")
    clean = [float(v) for v in values]
    if any(not math.isfinite(v) for v in clean):
        raise ValueError(f"{label} contains non-finite value")
    n = len(clean)
    mean = sum(clean) / n
    var = sum((x - mean) ** 2 for x in clean) / (n - 1)
    return mean, var


def compare_variants(
    control: list[float],
    treatment: list[float],
    *,
    alpha: float = 0.05,
    target_power: float = 0.80,
) -> ABComparisonReport:
    if not (0.0 < alpha < 1.0):
        raise ValueError("alpha must be in (0, 1)")
    if not (0.0 < target_power < 1.0):
        raise ValueError("target_power must be in (0, 1)")

    n1 = len(control)
    n2 = len(treatment)
    m1, v1 = _sample_mean_var(control, "control")
    m2, v2 = _sample_mean_var(treatment, "treatment")
    diff = m2 - m1

    se1 = v1 / n1
    se2 = v2 / n2
    se_sq = se1 + se2

    if se_sq == 0.0:
        df = float(n1 + n2 - 2)
        if diff == 0.0:
            return ABComparisonReport(
                control_n=n1,
                treatment_n=n2,
                control_mean=m1,
                treatment_mean=m2,
                diff_mean=0.0,
                ci_low=0.0,
                ci_high=0.0,
                t_stat=0.0,
                df=df,
                p_value=1.0,
                significant=False,
                observed_power=alpha,
                underpowered=alpha < target_power,
            )
        return ABComparisonReport(
            control_n=n1,
            treatment_n=n2,
            control_mean=m1,
            treatment_mean=m2,
            diff_mean=diff,
            ci_low=diff,
            ci_high=diff,
            t_stat=math.copysign(math.inf, diff),
            df=df,
            p_value=0.0,
            significant=True,
            observed_power=1.0,
            underpowered=False,
        )

    se = math.sqrt(se_sq)
    denom = (se1 * se1) / (n1 - 1) + (se2 * se2) / (n2 - 1)
    df = (se_sq * se_sq) / denom
    t_stat = diff / se
    p_value = _student_t_two_sided_p(abs(t_stat), df)
    t_crit = _student_t_crit(df, alpha)
    margin = t_crit * se

    z_crit = _norm_ppf(1.0 - alpha / 2.0)
    ncp = abs(diff) / se
    power = (1.0 - _norm_cdf(z_crit - ncp)) + _norm_cdf(-z_crit - ncp)

    return ABComparisonReport(
        control_n=n1,
        treatment_n=n2,
        control_mean=m1,
        treatment_mean=m2,
        diff_mean=diff,
        ci_low=diff - margin,
        ci_high=diff + margin,
        t_stat=t_stat,
        df=df,
        p_value=p_value,
        significant=p_value < alpha,
        observed_power=power,
        underpowered=power < target_power,
    )


def required_sample_size(
    mde: float,
    std_dev: float,
    *,
    alpha: float = 0.05,
    power: float = 0.80,
) -> int:
    if not math.isfinite(mde) or mde <= 0.0:
        raise ValueError("mde must be finite and > 0")
    if not math.isfinite(std_dev) or std_dev <= 0.0:
        raise ValueError("std_dev must be finite and > 0")
    if not (0.0 < alpha < 1.0) or not (0.0 < power < 1.0):
        raise ValueError("alpha and power must be in (0, 1)")
    z_alpha = _norm_ppf(1.0 - alpha / 2.0)
    z_beta = _norm_ppf(power)
    return math.ceil(2.0 * (((z_alpha + z_beta) * std_dev) / mde) ** 2)


def evaluate_experiment(
    events: list[InteractionEvent],
    funnel_steps: list[str] | tuple[str, ...],
    *,
    control_variant: str = "control",
    treatment_variant: str = "treatment",
    alpha: float = 0.05,
    target_power: float = 0.80,
) -> ExperimentReport:
    ctrl_events = [e for e in events if e.variant == control_variant]
    trt_events = [e for e in events if e.variant == treatment_variant]

    ctrl_summary = VariantSummary(
        variant=control_variant,
        funnel=compute_funnel(ctrl_events, funnel_steps),
        task_times=compute_task_times(ctrl_events),
        struggles=detect_struggles(ctrl_events),
    )
    trt_summary = VariantSummary(
        variant=treatment_variant,
        funnel=compute_funnel(trt_events, funnel_steps),
        task_times=compute_task_times(trt_events),
        struggles=detect_struggles(trt_events),
    )

    ctrl_durations, _ = _extract_task_durations(ctrl_events)
    trt_durations, _ = _extract_task_durations(trt_events)
    comparison = compare_variants(
        ctrl_durations, trt_durations, alpha=alpha, target_power=target_power
    )
    return ExperimentReport(
        control=ctrl_summary,
        treatment=trt_summary,
        task_time_comparison=comparison,
    )
