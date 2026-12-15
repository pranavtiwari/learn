"""Lesson 00-02 Reference Solution: property-based testing and mutation fuzzing."""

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


def _is_failure(predicate: Callable[[Any], Any], value: Any) -> bool:
    """A value fails when the predicate raises or returns a falsy result."""
    try:
        return not bool(predicate(value))
    except Exception:
        return True


def check_property(
    generate: Callable[[random.Random], Any],
    predicate: Callable[[Any], Any],
    *,
    trials: int = 100,
    seed: int = 0,
    shrink: Callable[[Any], Iterable[Any]] | None = None,
) -> PropertyResult:
    rng = random.Random(seed)
    for trial in range(trials):
        value = generate(rng)
        if _is_failure(predicate, value):
            current = value
            if shrink is not None:
                # Greedy minimization: take the first candidate that still
                # fails, restart from it, stop when no candidate fails.
                while True:
                    advanced = False
                    for candidate in shrink(current):
                        if candidate == current:
                            continue
                        if _is_failure(predicate, candidate):
                            current = candidate
                            advanced = True
                            break
                    if not advanced:
                        break
            return PropertyResult(
                passed=False,
                counterexample=current,
                trials_run=trial + 1,
                seed=seed,
            )
    return PropertyResult(passed=True, counterexample=None, trials_run=trials, seed=seed)


def shrink_towards_zero(value: int, predicate: Callable[[int], Any]) -> int:
    if _is_failure(predicate, 0):
        return 0
    if value >= 0:
        # Invariant: predicate(lo) passes, predicate(hi) fails.
        lo, hi = 0, value
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if _is_failure(predicate, mid):
                hi = mid
            else:
                lo = mid
        return hi
    # Negative side: predicate(hi) passes at 0, predicate(lo) fails at value.
    lo, hi = value, 0
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if _is_failure(predicate, mid):
            lo = mid
        else:
            hi = mid
    return lo


def int_candidates(value: int) -> list[int]:
    if value <= 0:
        return []
    candidates: list[int] = []
    for candidate in (0, value // 2, value - 1):
        if candidate != value and candidate >= 0 and candidate not in candidates:
            candidates.append(candidate)
    return candidates


def _mutate_once(data: bytes, rng: random.Random) -> bytes:
    if not data:
        return bytes([rng.randrange(256)])
    op = rng.randrange(5)
    buf = bytearray(data)
    if op == 0:
        # Flip a random bit.
        idx = rng.randrange(len(buf))
        buf[idx] ^= 1 << rng.randrange(8)
    elif op == 1:
        # Replace a random byte.
        idx = rng.randrange(len(buf))
        buf[idx] = rng.randrange(256)
    elif op == 2:
        # Insert a random byte.
        idx = rng.randrange(len(buf) + 1)
        buf.insert(idx, rng.randrange(256))
    elif op == 3:
        # Delete a random byte (keep the output non-empty).
        if len(buf) > 1:
            del buf[rng.randrange(len(buf))]
        else:
            buf[0] = rng.randrange(256)
    else:
        # Truncate to a non-empty prefix.
        if len(buf) > 1:
            del buf[rng.randrange(1, len(buf)):]
    return bytes(buf)


def mutate_bytes(data: bytes, rng: random.Random) -> bytes:
    if not data:
        return bytes([rng.randrange(256)])
    result = bytes(data)
    for _ in range(rng.randint(1, 3)):
        result = _mutate_once(result, rng)
    if not result:  # defensive: the contract promises non-empty output
        result = bytes([rng.randrange(256)])
    return result


def fuzz_bytes(
    target: Callable[[bytes], Any],
    *,
    seed: int = 0,
    iterations: int = 100,
    corpus: Iterable[bytes] = (),
) -> FuzzResult:
    rng = random.Random(seed)
    seeds = list(corpus)
    pool: list[bytes] = list(seeds)
    for i in range(iterations):
        if i < len(seeds):
            # First pass: feed every corpus seed as-is, in order.
            candidate = seeds[i]
        else:
            base = rng.choice(pool) if pool else b""
            candidate = mutate_bytes(base, rng)
            pool.append(candidate)
        if _is_failure(target, candidate):
            return FuzzResult(
                passed=False,
                failing_input=candidate,
                iterations_run=i + 1,
                seed=seed,
            )
    return FuzzResult(passed=True, failing_input=None, iterations_run=iterations, seed=seed)
