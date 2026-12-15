"""Lesson 14-03: A/B Testing & Experimentation Evaluator (starter)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass


def normal_cdf(x: float) -> float:
    """Standard normal CDF Phi(x) via math.erf."""
    raise NotImplementedError("TODO: implement normal_cdf")


def z_critical(alpha: float, two_sided: bool = True) -> float:
    """Critical z value: two-sided uses 1-alpha/2, one-sided 1-alpha."""
    raise NotImplementedError("TODO: implement z_critical")


def required_sample_size_continuous(
    sigma: float, mde: float, alpha: float = 0.05, power: float = 0.8
) -> int:
    """Per-group n for a continuous metric."""
    raise NotImplementedError("TODO: implement required_sample_size_continuous")


def required_sample_size_proportions(
    p_baseline: float, mde: float, alpha: float = 0.05, power: float = 0.8
) -> int:
    """Per-group n for a proportion, p2 = p1 + mde."""
    raise NotImplementedError("TODO: implement required_sample_size_proportions")


@dataclass(frozen=True)
class TTestResult:
    t_statistic: float
    df: float
    p_value: float


def welch_t_test(a: Sequence[float], b: Sequence[float]) -> TTestResult:
    """Two-sided Welch t-test (unequal variances), a minus b."""
    raise NotImplementedError("TODO: implement welch_t_test")


@dataclass(frozen=True)
class ZTestResult:
    z_statistic: float
    p_value: float


def two_proportion_z_test(
    successes_a: int, trials_a: int, successes_b: int, trials_b: int
) -> ZTestResult:
    """Two-sided pooled z-test for two proportions (a minus b)."""
    raise NotImplementedError("TODO: implement two_proportion_z_test")


@dataclass(frozen=True)
class SRMResult:
    chi_square: float
    df: int
    p_value: float


def srm_check(
    observed: Sequence[int], expected_proportions: Sequence[float]
) -> SRMResult:
    """Chi-square goodness-of-fit of observed counts vs expected proportions."""
    raise NotImplementedError("TODO: implement srm_check")


def cuped_theta(outcome: Sequence[float], covariate: Sequence[float]) -> float:
    """theta = Cov(y, x) / Var(x) using sample (ddof=1) estimators."""
    raise NotImplementedError("TODO: implement cuped_theta")


def cuped_adjust(
    outcome: Sequence[float],
    covariate: Sequence[float],
    theta: float | None = None,
) -> list[float]:
    """Adjusted outcome y - theta*(x - mean(x)); theta computed if None."""
    raise NotImplementedError("TODO: implement cuped_adjust")


def obrien_fleming_boundary(alpha: float, t: float) -> float:
    """OBF-style boundary z_{1-alpha/2} / sqrt(t) at information fraction t."""
    raise NotImplementedError("TODO: implement obrien_fleming_boundary")


def sequential_has_stopped(
    z_statistics: Sequence[float],
    information_fractions: Sequence[float],
    alpha: float = 0.05,
) -> bool:
    """True if any |z_k| exceeds its OBF boundary at its information fraction."""
    raise NotImplementedError("TODO: implement sequential_has_stopped")
