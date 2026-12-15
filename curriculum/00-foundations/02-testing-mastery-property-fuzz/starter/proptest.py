"""Lesson 00-02: Deterministic property-based testing and mutation fuzzing."""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any, Callable, Iterable


@dataclass(frozen=True)
class PropertyResult:
    passed: bool
    counterexample: object | None
    trials_run: int
    seed: int


@dataclass(frozen=True)
class FuzzResult:
    passed: bool
    failing_input: bytes | None
    iterations_run: int
    seed: int


def check_property(
    generate: Callable[[random.Random], Any],
    predicate: Callable[[Any], Any],
    *,
    trials: int = 100,
    seed: int = 0,
    shrink: Callable[[Any], Iterable[Any]] | None = None,
) -> PropertyResult:
    """Run `predicate` over generated values; shrink the first failure."""
    raise NotImplementedError("TODO: implement check_property")


def shrink_towards_zero(value: int, predicate: Callable[[int], Any]) -> int:
    """Return the minimal failing int between 0 and `value` inclusive."""
    raise NotImplementedError("TODO: implement shrink_towards_zero")


def int_candidates(value: int) -> list[int]:
    """Return smaller candidates for greedy shrinking of `value`."""
    raise NotImplementedError("TODO: implement int_candidates")


def mutate_bytes(data: bytes, rng: random.Random) -> bytes:
    """Apply 1-3 random mutations to `data`; output is always non-empty."""
    raise NotImplementedError("TODO: implement mutate_bytes")


def fuzz_bytes(
    target: Callable[[bytes], Any],
    *,
    seed: int = 0,
    iterations: int = 100,
    corpus: Iterable[bytes] = (),
) -> FuzzResult:
    """Feed corpus seeds, then mutants, to `target` until one fails."""
    raise NotImplementedError("TODO: implement fuzz_bytes")
