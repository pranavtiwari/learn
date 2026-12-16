"""Lesson 01-07: Probabilistic Data Structures — Bloom Filter, Count-Min Sketch & HyperLogLog."""

from __future__ import annotations

from typing import Any


class BloomFilter:
    """Space-efficient probabilistic set with zero false negatives."""

    def __init__(self, expected_items: int, fp_rate: float = 0.01) -> None:
        if expected_items <= 0:
            raise ValueError("expected_items must be > 0")
        if not (0.0 < fp_rate < 1.0):
            raise ValueError("fp_rate must be in (0, 1)")
        raise NotImplementedError("TODO: initialize BloomFilter bit array and hash count")

    @property
    def bit_size(self) -> int:
        raise NotImplementedError("TODO: implement bit_size")

    @property
    def num_hashes(self) -> int:
        raise NotImplementedError("TODO: implement num_hashes")

    def add(self, item: Any) -> None:
        """Insert `item` into the Bloom filter."""
        raise NotImplementedError("TODO: implement add")

    def __contains__(self, item: Any) -> bool:
        """Return False if definitely absent, True if probably present."""
        raise NotImplementedError("TODO: implement __contains__")

    def estimated_fp_rate(self) -> float:
        """Return theoretical false-positive probability given current insertions."""
        raise NotImplementedError("TODO: implement estimated_fp_rate")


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
        raise NotImplementedError("TODO: initialize CountMinSketch table")

    @property
    def width(self) -> int:
        raise NotImplementedError("TODO: implement width")

    @property
    def depth(self) -> int:
        raise NotImplementedError("TODO: implement depth")

    def add(self, item: Any, count: int = 1) -> None:
        """Increment estimated frequency of `item` by `count` (>= 0)."""
        raise NotImplementedError("TODO: implement add")

    def estimate(self, item: Any) -> int:
        """Return upper-bound frequency estimate for `item`."""
        raise NotImplementedError("TODO: implement estimate")

    def merge(self, other: CountMinSketch) -> CountMinSketch:
        """Return a new CountMinSketch summing `self` and `other`."""
        raise NotImplementedError("TODO: implement merge")


class HyperLogLog:
    """Cardinality estimator using 2^precision 1-byte registers."""

    def __init__(self, precision: int = 10) -> None:
        if not (4 <= precision <= 16):
            raise ValueError("precision must be in [4, 16]")
        raise NotImplementedError("TODO: initialize HyperLogLog registers")

    @property
    def precision(self) -> int:
        raise NotImplementedError("TODO: implement precision")

    def add(self, item: Any) -> None:
        """Observe `item` in the stream."""
        raise NotImplementedError("TODO: implement add")

    def count(self) -> float:
        """Return estimated number of distinct items."""
        raise NotImplementedError("TODO: implement count")

    def merge(self, other: HyperLogLog) -> HyperLogLog:
        """Return a new HyperLogLog representing the union of `self` and `other`."""
        raise NotImplementedError("TODO: implement merge")
