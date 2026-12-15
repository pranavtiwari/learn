"""Lesson 14-01: Floating-Point Survival Guide — IEEE-754, Welford & Log-Sum-Exp."""

from __future__ import annotations

import math
import struct
from typing import Iterable, Sequence


def ieee754_parts(x: float) -> tuple[int, int, int]:
    """Unpack a binary64 float into (sign, exponent, mantissa) integer bit fields."""
    bits = struct.unpack(">Q", struct.pack(">d", float(x)))[0]
    sign = (bits >> 63) & 0x1
    exponent = (bits >> 52) & 0x7FF
    mantissa = bits & ((1 << 52) - 1)
    return sign, exponent, mantissa


def kahan_sum(values: Iterable[float]) -> float:
    """Sum floating-point numbers using Kahan compensated summation."""
    total = 0.0
    comp = 0.0
    for x in values:
        y = float(x) - comp
        t = total + y
        comp = (t - total) - y
        total = t
    return total


class WelfordStats:
    """Numerically stable streaming mean/variance accumulator with O(1) merge."""

    def __init__(self) -> None:
        self.count: int = 0
        self.mean: float = 0.0
        self._m2: float = 0.0

    def update(self, x: float) -> None:
        """Incorporate a single observation x in O(1) time and space."""
        val = float(x)
        self.count += 1
        delta = val - self.mean
        self.mean += delta / self.count
        delta2 = val - self.mean
        self._m2 += delta * delta2

    def variance(self, ddof: int = 0) -> float:
        """Return population (ddof=0) or sample (ddof=1) variance."""
        if ddof < 0 or self.count <= ddof:
            raise ValueError(f"need count > ddof (got count={self.count}, ddof={ddof})")
        return self._m2 / (self.count - ddof)

    def stddev(self, ddof: int = 0) -> float:
        """Return standard deviation (sqrt of variance)."""
        return math.sqrt(self.variance(ddof=ddof))

    def merge(self, other: WelfordStats) -> WelfordStats:
        """Combine self and other into a new WelfordStats via Chan's formula."""
        out = WelfordStats()
        if self.count == 0:
            out.count = other.count
            out.mean = other.mean
            out._m2 = other._m2
            return out
        if other.count == 0:
            out.count = self.count
            out.mean = self.mean
            out._m2 = self._m2
            return out

        total_count = self.count + other.count
        delta = other.mean - self.mean
        out.count = total_count
        out.mean = self.mean + delta * (other.count / total_count)
        out._m2 = self._m2 + other._m2 + (delta * delta) * (self.count * other.count / total_count)
        return out


def log_sum_exp(xs: Sequence[float]) -> float:
    """Compute log(sum(exp(x))) stably without overflow or underflow."""
    if not xs:
        raise ValueError("log_sum_exp requires a non-empty sequence")
    m = max(xs)
    if math.isinf(m):
        return float(m)
    total = math.fsum(math.exp(x - m) for x in xs)
    return m + math.log(total)


def stable_softmax(logits: Sequence[float]) -> list[float]:
    """Compute numerically stable softmax probabilities summing to 1.0."""
    if not logits:
        raise ValueError("stable_softmax requires a non-empty sequence")
    m = max(logits)
    exps = [math.exp(x - m) for x in logits]
    denom = math.fsum(exps)
    return [e / denom for e in exps]


def stable_log_softmax(logits: Sequence[float]) -> list[float]:
    """Compute log(softmax(logits)) directly via log_sum_exp without underflow."""
    lse = log_sum_exp(logits)
    return [x - lse for x in logits]


def cross_entropy_loss(logits: Sequence[float], target_idx: int) -> float:
    """Compute -log(softmax(logits)[target_idx]) stably."""
    if not logits:
        raise ValueError("cross_entropy_loss requires non-empty logits")
    if target_idx < 0 or target_idx >= len(logits):
        raise IndexError(f"target_idx {target_idx} out of range [0, {len(logits)})")
    return -stable_log_softmax(logits)[target_idx]
