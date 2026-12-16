"""Lesson 01-07 Reference Solution: Bloom Filter, Count-Min Sketch & HyperLogLog."""

from __future__ import annotations

import hashlib
import math
from typing import Any


def _to_bytes(item: Any) -> bytes:
    if isinstance(item, bytes):
        return b"b:" + item
    return f"{type(item).__qualname__}:{item}".encode("utf-8")


def _double_hash(item: Any) -> tuple[int, int]:
    digest = hashlib.sha256(_to_bytes(item)).digest()
    h1 = int.from_bytes(digest[:8], "big")
    h2 = int.from_bytes(digest[8:16], "big") | 1
    return h1, h2


class BloomFilter:
    """Space-efficient probabilistic set with zero false negatives."""

    def __init__(self, expected_items: int, fp_rate: float = 0.01) -> None:
        if expected_items <= 0:
            raise ValueError("expected_items must be > 0")
        if not (0.0 < fp_rate < 1.0):
            raise ValueError("fp_rate must be in (0, 1)")

        ln2 = math.log(2.0)
        m = max(8, math.ceil(-(expected_items * math.log(fp_rate)) / (ln2 * ln2)))
        k = max(1, round((m / expected_items) * ln2))

        self._m = m
        self._k = k
        self._items_added = 0
        self._bits = bytearray((m + 7) // 8)

    @property
    def bit_size(self) -> int:
        return self._m

    @property
    def num_hashes(self) -> int:
        return self._k

    def _indices(self, item: Any) -> list[int]:
        h1, h2 = _double_hash(item)
        return [(h1 + i * h2) % self._m for i in range(self._k)]

    def add(self, item: Any) -> None:
        for bit_idx in self._indices(item):
            self._bits[bit_idx >> 3] |= 1 << (bit_idx & 7)
        self._items_added += 1

    def __contains__(self, item: Any) -> bool:
        for bit_idx in self._indices(item):
            if not (self._bits[bit_idx >> 3] & (1 << (bit_idx & 7))):
                return False
        return True

    def estimated_fp_rate(self) -> float:
        return (1.0 - math.exp(-(self._k * self._items_added) / self._m)) ** self._k


class CountMinSketch:
    """Sub-linear frequency estimator supporting conservative updates and merging."""

    def __init__(
        self,
        epsilon: float = 0.01,
        delta: float = 0.01,
        conservative: bool = False,
    ) -> None:
        if not (0.0 < epsilon < 1.0) or not (0.0 < delta < 1.0):
            raise ValueError("epsilon and delta must be in (0, 1)")
        self._epsilon = epsilon
        self._delta = delta
        self._conservative = conservative
        self._width = max(2, math.ceil(math.e / epsilon))
        self._depth = max(1, math.ceil(math.log(1.0 / delta)))
        self._table: list[list[int]] = [[0] * self._width for _ in range(self._depth)]

    @property
    def width(self) -> int:
        return self._width

    @property
    def depth(self) -> int:
        return self._depth

    def _columns(self, item: Any) -> list[int]:
        h1, h2 = _double_hash(item)
        # Mix row index quadratically to avoid linear-correlation artifacts
        return [(h1 + (row + 1) * h2 + row * row * 0x9E3779B97F4A7C15) % self._width for row in range(self._depth)]

    def add(self, item: Any, count: int = 1) -> None:
        if count < 0:
            raise ValueError("count must be >= 0")
        if count == 0:
            return
        cols = self._columns(item)
        if self._conservative:
            target = min(self._table[r][cols[r]] for r in range(self._depth)) + count
            for r in range(self._depth):
                if self._table[r][cols[r]] < target:
                    self._table[r][cols[r]] = target
        else:
            for r in range(self._depth):
                self._table[r][cols[r]] += count

    def estimate(self, item: Any) -> int:
        cols = self._columns(item)
        return min(self._table[r][cols[r]] for r in range(self._depth))

    def merge(self, other: CountMinSketch) -> CountMinSketch:
        if self._width != other._width or self._depth != other._depth:
            raise ValueError("cannot merge sketches with different dimensions")
        merged = CountMinSketch(self._epsilon, self._delta, conservative=self._conservative)
        merged._table = [
            [self._table[r][c] + other._table[r][c] for c in range(self._width)]
            for r in range(self._depth)
        ]
        return merged


class HyperLogLog:
    """Cardinality estimator using 2^precision registers."""

    def __init__(self, precision: int = 10) -> None:
        if not (4 <= precision <= 16):
            raise ValueError("precision must be in [4, 16]")
        self._p = precision
        self._m = 1 << precision
        self._registers = bytearray(self._m)

    @property
    def precision(self) -> int:
        return self._p

    def _alpha(self) -> float:
        if self._m == 16:
            return 0.673
        if self._m == 32:
            return 0.697
        if self._m == 64:
            return 0.709
        return 0.7213 / (1.0 + 1.079 / self._m)

    def add(self, item: Any) -> None:
        h, _ = _double_hash(item)
        rem_bits = 64 - self._p
        idx = h >> rem_bits
        w = h & ((1 << rem_bits) - 1)
        rho = (rem_bits + 1) if w == 0 else ((rem_bits - w.bit_length()) + 1)
        if rho > self._registers[idx]:
            self._registers[idx] = rho

    def count(self) -> float:
        inv_sum = sum(2.0 ** (-r) for r in self._registers)
        raw = self._alpha() * (self._m * self._m) / inv_sum
        if raw <= 2.5 * self._m:
            zeros = self._registers.count(0)
            if zeros > 0:
                return self._m * math.log(self._m / zeros)
        return raw

    def merge(self, other: HyperLogLog) -> HyperLogLog:
        if self._p != other._p:
            raise ValueError("cannot merge HyperLogLog with different precision")
        merged = HyperLogLog(self._p)
        for i in range(self._m):
            merged._registers[i] = max(self._registers[i], other._registers[i])
        return merged
