"""Lesson 14-03: A/B Testing & Experimentation Evaluator.

Power sizing, Welch's t-test, two-proportion z-test, SRM chi-square,
CUPED variance reduction, and O'Brien-Fleming sequential boundaries.
Standard library only: incomplete beta / gamma are implemented here
with ``math.lgamma`` and continued fractions (Numerical Recipes style).
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence
from dataclasses import dataclass


# ---------------------------------------------------------------------------
# Normal helpers
# ---------------------------------------------------------------------------

def normal_cdf(x: float) -> float:
    """Standard normal CDF Phi(x) via math.erf."""
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def z_critical(alpha: float, two_sided: bool = True) -> float:
    """Critical z value: two-sided uses 1-alpha/2, one-sided 1-alpha."""
    if not (0.0 < alpha < 1.0):
        raise ValueError("alpha must be in (0, 1)")
    nd = statistics.NormalDist()
    if two_sided:
        return nd.inv_cdf(1.0 - alpha / 2.0)
    return nd.inv_cdf(1.0 - alpha)


def _validate_alpha_power(alpha: float, power: float) -> None:
    if not (0.0 < alpha < 1.0):
        raise ValueError("alpha must be in (0, 1)")
    if not (0.0 < power < 1.0):
        raise ValueError("power must be in (0, 1)")


# ---------------------------------------------------------------------------
# Sample-size / power analysis
# ---------------------------------------------------------------------------

def required_sample_size_continuous(
    sigma: float, mde: float, alpha: float = 0.05, power: float = 0.8
) -> int:
    """Per-group n for a continuous metric: ceil(2 sigma^2 (z_a+z_p)^2 / mde^2)."""
    if sigma <= 0:
        raise ValueError("sigma must be > 0")
    if mde <= 0:
        raise ValueError("mde must be > 0")
    _validate_alpha_power(alpha, power)
    z_alpha = z_critical(alpha, two_sided=True)
    z_power = statistics.NormalDist().inv_cdf(power)
    return math.ceil(2.0 * sigma * sigma * (z_alpha + z_power) ** 2 / (mde * mde))


def required_sample_size_proportions(
    p_baseline: float, mde: float, alpha: float = 0.05, power: float = 0.8
) -> int:
    """Per-group n for a proportion: p2 = p1 + mde, pooled/unpooled SE formula."""
    _validate_alpha_power(alpha, power)
    p1 = p_baseline
    p2 = p1 + mde
    if not (0.0 < p1 < 1.0):
        raise ValueError("p_baseline must be in (0, 1)")
    if not (0.0 < p2 < 1.0):
        raise ValueError("p_baseline + mde must be in (0, 1)")
    if mde == 0:
        raise ValueError("mde must be non-zero")
    pbar = (p1 + p2) / 2.0
    z_alpha = z_critical(alpha, two_sided=True)
    z_power = statistics.NormalDist().inv_cdf(power)
    numerator = (
        z_alpha * math.sqrt(2.0 * pbar * (1.0 - pbar))
        + z_power * math.sqrt(p1 * (1.0 - p1) + p2 * (1.0 - p2))
    ) ** 2
    return math.ceil(numerator / (mde * mde))


# ---------------------------------------------------------------------------
# Incomplete beta (for Student-t tail) — continued fraction (betacf)
# ---------------------------------------------------------------------------

def _betacf(a: float, b: float, x: float) -> float:
    max_iter = 200
    eps = 3.0e-14
    fpmin = 1.0e-300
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
    """Regularized incomplete beta I_x(a, b)."""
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


# ---------------------------------------------------------------------------
# Incomplete gamma (for chi-square tail) — series / continued fraction
# ---------------------------------------------------------------------------

def _gser(a: float, x: float) -> float:
    """Regularized lower incomplete gamma P(a, x) via series (x < a+1)."""
    max_iter = 1000
    eps = 3.0e-14
    ap = a
    total = 1.0 / a
    delta = total
    for _ in range(max_iter):
        ap += 1.0
        delta *= x / ap
        total += delta
        if abs(delta) < abs(total) * eps:
            break
    return total * math.exp(-x + a * math.log(x) - math.lgamma(a))


def _gcf(a: float, x: float) -> float:
    """Regularized upper incomplete gamma Q(a, x) via continued fraction."""
    max_iter = 1000
    eps = 3.0e-14
    fpmin = 1.0e-300
    b = x + 1.0 - a
    c = 1.0 / fpmin
    d = 1.0 / b
    h = d
    for i in range(1, max_iter + 1):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < fpmin:
            d = fpmin
        c = b + an / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return math.exp(-x + a * math.log(x) - math.lgamma(a)) * h


def _gammaincc(a: float, x: float) -> float:
    """Regularized upper incomplete gamma Q(a, x) = Gamma(a, x) / Gamma(a)."""
    if a <= 0:
        raise ValueError("a must be > 0")
    if x < 0:
        raise ValueError("x must be >= 0")
    if x == 0.0:
        return 1.0
    if x < a + 1.0:
        return 1.0 - _gser(a, x)
    return _gcf(a, x)


# ---------------------------------------------------------------------------
# Welch's t-test
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TTestResult:
    t_statistic: float
    df: float
    p_value: float


def _mean(xs: Sequence[float]) -> float:
    return sum(xs) / len(xs)


def _sample_variance(xs: Sequence[float], mean: float) -> float:
    return sum((x - mean) ** 2 for x in xs) / (len(xs) - 1)


def welch_t_test(a: Sequence[float], b: Sequence[float]) -> TTestResult:
    """Two-sided Welch t-test (unequal variances), a minus b."""
    na, nb = len(a), len(b)
    if na < 2 or nb < 2:
        raise ValueError("each sample must have at least 2 observations")
    ma, mb = _mean(a), _mean(b)
    va, vb = _sample_variance(a, ma), _sample_variance(b, mb)
    se2 = va / na + vb / nb
    if se2 == 0.0:
        # Degenerate constant samples.
        if ma == mb:
            return TTestResult(t_statistic=0.0, df=float(na + nb - 2), p_value=1.0)
        t = math.inf if ma > mb else -math.inf
        return TTestResult(t_statistic=t, df=float(na + nb - 2), p_value=0.0)
    t = (ma - mb) / math.sqrt(se2)
    denom = (va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1)
    df = se2 * se2 / denom if denom > 0 else float(na + nb - 2)
    x = df / (df + t * t)
    p_value = _betainc(df / 2.0, 0.5, x)
    return TTestResult(
        t_statistic=t, df=df, p_value=min(1.0, max(0.0, p_value))
    )


# ---------------------------------------------------------------------------
# Two-proportion z-test
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ZTestResult:
    z_statistic: float
    p_value: float


def two_proportion_z_test(
    successes_a: int, trials_a: int, successes_b: int, trials_b: int
) -> ZTestResult:
    """Two-sided pooled z-test for two proportions (a minus b)."""
    for successes, trials in ((successes_a, trials_a), (successes_b, trials_b)):
        if trials <= 0:
            raise ValueError("trials must be > 0")
        if successes < 0 or successes > trials:
            raise ValueError("successes must satisfy 0 <= successes <= trials")
    pa = successes_a / trials_a
    pb = successes_b / trials_b
    p_pool = (successes_a + successes_b) / (trials_a + trials_b)
    se = math.sqrt(p_pool * (1.0 - p_pool) * (1.0 / trials_a + 1.0 / trials_b))
    if se == 0.0:
        return ZTestResult(z_statistic=0.0, p_value=1.0)
    z = (pa - pb) / se
    # 2*(1-Phi(|z|)); erfc form keeps tiny tails accurate (no cancellation).
    p_value = math.erfc(abs(z) / math.sqrt(2.0))
    return ZTestResult(z_statistic=z, p_value=min(1.0, max(0.0, p_value)))


# ---------------------------------------------------------------------------
# SRM check (sample ratio mismatch)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SRMResult:
    chi_square: float
    df: int
    p_value: float


def srm_check(
    observed: Sequence[int], expected_proportions: Sequence[float]
) -> SRMResult:
    """Chi-square goodness-of-fit of observed counts vs expected proportions."""
    if len(observed) != len(expected_proportions):
        raise ValueError("observed and expected_proportions must have equal length")
    if len(observed) < 2:
        raise ValueError("at least 2 categories are required")
    if any(p <= 0 for p in expected_proportions):
        raise ValueError("expected proportions must be > 0")
    if abs(sum(expected_proportions) - 1.0) > 1e-6:
        raise ValueError("expected proportions must sum to 1")
    if any(o < 0 for o in observed):
        raise ValueError("observed counts must be >= 0")
    total = sum(observed)
    if total <= 0:
        raise ValueError("observed total must be > 0")
    chi2 = 0.0
    for o, p in zip(observed, expected_proportions):
        e = total * p
        chi2 += (o - e) ** 2 / e
    df = len(observed) - 1
    p_value = _gammaincc(df / 2.0, chi2 / 2.0)
    return SRMResult(
        chi_square=chi2, df=df, p_value=min(1.0, max(0.0, p_value))
    )


# ---------------------------------------------------------------------------
# CUPED
# ---------------------------------------------------------------------------

def _validate_pair(outcome: Sequence[float], covariate: Sequence[float]) -> None:
    if len(outcome) != len(covariate):
        raise ValueError("outcome and covariate must have equal length")
    if len(outcome) < 2:
        raise ValueError("at least 2 observations are required")


def cuped_theta(outcome: Sequence[float], covariate: Sequence[float]) -> float:
    """theta = Cov(y, x) / Var(x), sample (ddof=1) cov/var — ratio is ddof-free."""
    _validate_pair(outcome, covariate)
    n = len(outcome)
    mx = _mean(covariate)
    my = _mean(outcome)
    var_x = sum((x - mx) ** 2 for x in covariate) / (n - 1)
    if var_x <= 0:
        raise ValueError("covariate variance must be > 0")
    cov = sum((y - my) * (x - mx) for y, x in zip(outcome, covariate)) / (n - 1)
    return cov / var_x


def cuped_adjust(
    outcome: Sequence[float],
    covariate: Sequence[float],
    theta: float | None = None,
) -> list[float]:
    """Adjusted outcome y - theta*(x - mean(x)); theta computed if None."""
    _validate_pair(outcome, covariate)
    if theta is None:
        theta = cuped_theta(outcome, covariate)
    mx = _mean(covariate)
    return [y - theta * (x - mx) for y, x in zip(outcome, covariate)]


# ---------------------------------------------------------------------------
# Sequential testing: O'Brien-Fleming boundary
# ---------------------------------------------------------------------------

def obrien_fleming_boundary(alpha: float, t: float) -> float:
    """OBF-style boundary z_{1-alpha/2} / sqrt(t) at information fraction t."""
    if not (0.0 < alpha < 1.0):
        raise ValueError("alpha must be in (0, 1)")
    if not (0.0 < t <= 1.0):
        raise ValueError("information fraction t must be in (0, 1]")
    return z_critical(alpha, two_sided=True) / math.sqrt(t)


def sequential_has_stopped(
    z_statistics: Sequence[float],
    information_fractions: Sequence[float],
    alpha: float = 0.05,
) -> bool:
    """True if any |z_k| exceeds its OBF boundary at its information fraction."""
    if len(z_statistics) != len(information_fractions):
        raise ValueError("z_statistics and information_fractions must have equal length")
    if len(z_statistics) == 0:
        raise ValueError("at least one look is required")
    if not (0.0 < alpha < 1.0):
        raise ValueError("alpha must be in (0, 1)")
    for z, t in zip(z_statistics, information_fractions):
        boundary = obrien_fleming_boundary(alpha, t)  # also range-checks t
        if abs(z) > boundary:
            return True
    return False
