"""Lesson 14-04: Monte Carlo simulation, variance reduction, and tail risk."""

from __future__ import annotations

import random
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
    raise NotImplementedError("TODO: implement _mean_se")


def naive_estimate(
    sampler: Sampler, payoff: Callable[[float], float], n: int, seed: int = 0
) -> Estimate:
    """Plain Monte Carlo: average payoff(sampler(rng)) over n seeded draws."""
    raise NotImplementedError("TODO: implement naive_estimate")


def antithetic_estimate(
    uniform_sampler: UniformSampler,
    payoff: Callable[[float], float],
    n_pairs: int,
    seed: int = 0,
) -> Estimate:
    """Average over antithetic pairs; Estimate.n counts pairs, not draws."""
    raise NotImplementedError("TODO: implement antithetic_estimate")


def control_variate_estimate(
    sampler: Sampler,
    payoff: Callable[[float], float],
    control: Callable[[float], float],
    control_mean: float,
    n: int,
    seed: int = 0,
) -> Estimate:
    """Reduce variance with beta=cov(y,c)/var(c); beta=0 fallback if var(c)==0."""
    raise NotImplementedError("TODO: implement control_variate_estimate")


def stratified_estimate(
    uniform_sampler: UniformSampler,
    payoff: Callable[[float], float],
    n_strata: int,
    samples_per_stratum: int,
    seed: int = 0,
) -> Estimate:
    """Stratified sampling over [0,1): u=(s+rng.random())/n_strata per stratum."""
    raise NotImplementedError("TODO: implement stratified_estimate")


def percentile(data: Sequence[float], q: float) -> float:
    """Empirical quantile with linear interpolation (numpy default 'linear')."""
    raise NotImplementedError("TODO: implement percentile")


def bootstrap_ci(
    data: Sequence[float],
    statistic: Callable[[list[float]], float] | None = None,
    n_boot: int = 1000,
    seed: int = 0,
    alpha: float = 0.05,
) -> tuple[float, float]:
    """Percentile bootstrap CI at level 1-alpha (default statistic: mean)."""
    raise NotImplementedError("TODO: implement bootstrap_ci")


def value_at_risk(losses: Sequence[float], confidence: float = 0.95) -> float:
    """Empirical VaR by nearest-rank: sorted[ceil(confidence*n)-1], clamped."""
    raise NotImplementedError("TODO: implement value_at_risk")


def expected_shortfall(losses: Sequence[float], confidence: float = 0.95) -> float:
    """Mean of losses at or beyond VaR(confidence)."""
    raise NotImplementedError("TODO: implement expected_shortfall")


def normal_sf(x: float) -> float:
    """Standard-normal survival function P(X > x) = 0.5*erfc(x/sqrt(2))."""
    raise NotImplementedError("TODO: implement normal_sf")


def naive_tail_estimate(
    threshold: float, mu: float, sigma: float, n: int, seed: int = 0
) -> Estimate:
    """Naive estimate of P(X > threshold) for X ~ N(mu, sigma) via indicators."""
    raise NotImplementedError("TODO: implement naive_tail_estimate")


def importance_sampling_tail(
    threshold: float,
    mu: float,
    sigma: float,
    n: int,
    seed: int = 0,
    shift: float | None = None,
) -> Estimate:
    """Estimate P(X > threshold) by sampling N(mu+shift, sigma) and reweighting.

    Default shift is ``max(0.0, threshold - mu)`` (puts proposal mean at the
    threshold without shifting downward); weights are likelihood ratios in log space.
    """
    raise NotImplementedError("TODO: implement importance_sampling_tail")
