"""Lesson 14-04: Monte Carlo simulation, variance reduction, and tail risk."""

from __future__ import annotations

import math
import random
import statistics
from collections.abc import Callable, Sequence
from dataclasses import dataclass

Sampler = Callable[[random.Random], float]
UniformSampler = Callable[[float], float]


@dataclass(frozen=True)
class Estimate:
    value: float
    standard_error: float
    n: int


def _mean_se(values: Sequence[float]) -> tuple[float, float]:
    """Mean and standard error (sample sd, ddof=1, / sqrt(n)); se=0.0 if n<2."""
    if len(values) < 1:
        raise ValueError("values must be non-empty")
    mean = statistics.fmean(values)
    if len(values) < 2:
        return mean, 0.0
    return mean, statistics.stdev(values) / math.sqrt(len(values))


def naive_estimate(
    sampler: Sampler, payoff: Callable[[float], float], n: int, seed: int = 0
) -> Estimate:
    """Plain Monte Carlo: average payoff(sampler(rng)) over n seeded draws."""
    if n < 1:
        raise ValueError("n must be >= 1")
    rng = random.Random(seed)
    values = [payoff(sampler(rng)) for _ in range(n)]
    mean, se = _mean_se(values)
    return Estimate(value=mean, standard_error=se, n=n)


def antithetic_estimate(
    uniform_sampler: UniformSampler,
    payoff: Callable[[float], float],
    n_pairs: int,
    seed: int = 0,
) -> Estimate:
    """Average over antithetic pairs; Estimate.n counts pairs, not draws.

    Per pair draw u ~ U[0,1) and average payoff(f(u)) with payoff(f(1-u)).
    For monotone payoff the pair average is far less variable than either leg.
    """
    if n_pairs < 1:
        raise ValueError("n_pairs must be >= 1")
    rng = random.Random(seed)
    pair_averages = []
    for _ in range(n_pairs):
        u = rng.random()
        pair_averages.append(
            0.5 * (payoff(uniform_sampler(u)) + payoff(uniform_sampler(1.0 - u)))
        )
    mean, se = _mean_se(pair_averages)
    return Estimate(value=mean, standard_error=se, n=n_pairs)


def control_variate_estimate(
    sampler: Sampler,
    payoff: Callable[[float], float],
    control: Callable[[float], float],
    control_mean: float,
    n: int,
    seed: int = 0,
) -> Estimate:
    """Reduce variance with a correlated control of known mean.

    Adjusted samples are y - beta*(c - control_mean) with the sample
    regression coefficient beta = cov(y, c) / var(c) (ddof=1 ratio).
    Falls back to beta=0 (naive values) when var(c) is zero (within
    numerical tolerance) or n<2.
    """
    if n < 1:
        raise ValueError("n must be >= 1")
    rng = random.Random(seed)
    ys: list[float] = []
    cs: list[float] = []
    for _ in range(n):
        x = sampler(rng)
        ys.append(payoff(x))
        cs.append(control(x))
    beta = 0.0
    if n >= 2:
        mean_y = statistics.fmean(ys)
        mean_c = statistics.fmean(cs)
        var_c = sum((c - mean_c) ** 2 for c in cs) / (n - 1)
        scale_sq = max(1.0, mean_c * mean_c)
        if var_c > 1e-24 * scale_sq:
            cov_yc = sum((y - mean_y) * (c - mean_c) for y, c in zip(ys, cs)) / (n - 1)
            beta = cov_yc / var_c
    adjusted = [y - beta * (c - control_mean) for y, c in zip(ys, cs)]
    mean, se = _mean_se(adjusted)
    return Estimate(value=mean, standard_error=se, n=n)


def stratified_estimate(
    uniform_sampler: UniformSampler,
    payoff: Callable[[float], float],
    n_strata: int,
    samples_per_stratum: int,
    seed: int = 0,
) -> Estimate:
    """Stratified sampling over [0,1): one slice of u per stratum.

    Stratum s draws u = (s + rng.random()) / n_strata. The estimate is the
    mean of per-stratum means; SE = sqrt(sum(var_s / n_s)) / n_strata with
    sample var_s (zero contribution when a stratum has < 2 samples).
    """
    if n_strata < 1:
        raise ValueError("n_strata must be >= 1")
    if samples_per_stratum < 1:
        raise ValueError("samples_per_stratum must be >= 1")
    rng = random.Random(seed)
    stratum_means: list[float] = []
    var_sum = 0.0
    for s in range(n_strata):
        values = []
        for _ in range(samples_per_stratum):
            u = (s + rng.random()) / n_strata
            values.append(payoff(uniform_sampler(u)))
        stratum_means.append(statistics.fmean(values))
        if len(values) >= 2:
            var_sum += statistics.variance(values) / len(values)
    estimate = statistics.fmean(stratum_means)
    se = math.sqrt(var_sum) / n_strata
    return Estimate(
        value=estimate, standard_error=se, n=n_strata * samples_per_stratum
    )


def percentile(data: Sequence[float], q: float) -> float:
    """Empirical quantile with linear interpolation (numpy default 'linear')."""
    if len(data) == 0:
        raise ValueError("data must be non-empty")
    if not (0.0 <= q <= 1.0):
        raise ValueError("q must satisfy 0 <= q <= 1")
    ordered = sorted(data)
    rank = q * (len(ordered) - 1)
    lo = math.floor(rank)
    hi = math.ceil(rank)
    if lo == hi:
        return float(ordered[int(rank)])
    frac = rank - lo
    return float(ordered[lo] * (1.0 - frac) + ordered[hi] * frac)


def bootstrap_ci(
    data: Sequence[float],
    statistic: Callable[[list[float]], float] | None = None,
    n_boot: int = 1000,
    seed: int = 0,
    alpha: float = 0.05,
) -> tuple[float, float]:
    """Percentile bootstrap CI at level 1-alpha for `statistic` (default mean)."""
    if len(data) == 0:
        raise ValueError("data must be non-empty")
    if n_boot < 1:
        raise ValueError("n_boot must be >= 1")
    if not (0.0 < alpha < 1.0):
        raise ValueError("alpha must satisfy 0 < alpha < 1")
    if statistic is None:
        statistic = statistics.fmean
    values = list(data)
    rng = random.Random(seed)
    boot_stats = [
        statistic(rng.choices(values, k=len(values))) for _ in range(n_boot)
    ]
    return percentile(boot_stats, alpha / 2.0), percentile(
        boot_stats, 1.0 - alpha / 2.0
    )


def value_at_risk(losses: Sequence[float], confidence: float = 0.95) -> float:
    """Empirical VaR by nearest-rank: sorted[ceil(confidence*n)-1], clamped."""
    if len(losses) == 0:
        raise ValueError("losses must be non-empty")
    if not (0.0 < confidence < 1.0):
        raise ValueError("confidence must satisfy 0 < confidence < 1")
    ordered = sorted(losses)
    index = math.ceil(round(confidence * len(ordered), 12)) - 1
    index = max(0, min(index, len(ordered) - 1))
    return float(ordered[index])


def expected_shortfall(losses: Sequence[float], confidence: float = 0.95) -> float:
    """Mean of losses at or beyond VaR(confidence) (always non-empty)."""
    var = value_at_risk(losses, confidence)
    tail = [float(x) for x in losses if x >= var]
    return statistics.fmean(tail)


def normal_sf(x: float) -> float:
    """Standard-normal survival function P(X > x) = 0.5*erfc(x/sqrt(2))."""
    return 0.5 * math.erfc(x / math.sqrt(2.0))


def naive_tail_estimate(
    threshold: float, mu: float, sigma: float, n: int, seed: int = 0
) -> Estimate:
    """Naive estimate of P(X > threshold) for X ~ N(mu, sigma) via indicators."""
    if sigma <= 0:
        raise ValueError("sigma must be > 0")
    return naive_estimate(
        lambda rng: rng.gauss(mu, sigma),
        lambda x: 1.0 if x > threshold else 0.0,
        n,
        seed=seed,
    )


def _log_normal_pdf(x: float, mean: float, sigma: float) -> float:
    return (
        -0.5 * ((x - mean) / sigma) ** 2
        - math.log(sigma)
        - 0.5 * math.log(2.0 * math.pi)
    )


def importance_sampling_tail(
    threshold: float,
    mu: float,
    sigma: float,
    n: int,
    seed: int = 0,
    shift: float | None = None,
) -> Estimate:
    """Estimate P(X > threshold) for X ~ N(mu, sigma) by exponential tilting.

    Samples from the shifted proposal N(mu+shift, sigma) (default shift
    ``max(0.0, threshold - mu)`` puts the proposal mean at the threshold when
    ``threshold > mu`` and avoids shifting downward when ``threshold < mu``)
    and reweights each tail hit by
    w = phi(x; mu, sigma) / phi(x; mu+shift, sigma), computed in log space.
    """
    if sigma <= 0:
        raise ValueError("sigma must be > 0")
    if n < 1:
        raise ValueError("n must be >= 1")
    if shift is None:
        shift = max(0.0, threshold - mu)
    proposal_mean = mu + shift
    rng = random.Random(seed)
    values: list[float] = []
    for _ in range(n):
        x = rng.gauss(proposal_mean, sigma)
        if x > threshold:
            log_w = _log_normal_pdf(x, mu, sigma) - _log_normal_pdf(
                x, proposal_mean, sigma
            )
            values.append(math.exp(log_w))
        else:
            values.append(0.0)
    mean, se = _mean_se(values)
    return Estimate(value=mean, standard_error=se, n=n)
