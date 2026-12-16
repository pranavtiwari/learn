"""Lesson 18-06: folded-stack profiles and differential flamegraphs (starter)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

Profile = dict[tuple[str, ...], int]


@dataclass(frozen=True)
class Hotspot:
    """One ranked frame path."""

    path: tuple[str, ...]
    samples: int
    percent: float


@dataclass(frozen=True)
class DiffEntry:
    """Normalized inclusive delta for one stack prefix."""

    path: tuple[str, ...]
    baseline_samples: int
    candidate_samples: int
    baseline_percent: float
    candidate_percent: float
    delta_percent_points: float


def parse_folded(text: str) -> Profile:
    """Parse folded-stack text; blank/`#` lines skipped, duplicates summed."""
    raise NotImplementedError("TODO: implement parse_folded")


def to_folded(profile: Mapping[tuple[str, ...], int]) -> str:
    """Serialize a profile to folded text, stacks sorted lexicographically."""
    raise NotImplementedError("TODO: implement to_folded")


def total_samples(profile: Mapping[tuple[str, ...], int]) -> int:
    """Sum of all leaf sample counts."""
    raise NotImplementedError("TODO: implement total_samples")


def combine_profiles(a: Mapping[tuple[str, ...], int], b: Mapping[tuple[str, ...], int]) -> Profile:
    """Sum two profiles stack-by-stack."""
    raise NotImplementedError("TODO: implement combine_profiles")


def inclusive_counts(profile: Mapping[tuple[str, ...], int]) -> Profile:
    """Attribute each stack's samples to every prefix of the stack."""
    raise NotImplementedError("TODO: implement inclusive_counts")


def self_counts(profile: Mapping[tuple[str, ...], int]) -> Profile:
    """Leaf-only attribution: a copy of the profile itself."""
    raise NotImplementedError("TODO: implement self_counts")


def hotspots(
    profile: Mapping[tuple[str, ...], int], top_n: int = 10, by: str = "self"
) -> list[Hotspot]:
    """Top paths by samples; ``by`` is ``"self"`` or ``"inclusive"``."""
    raise NotImplementedError("TODO: implement hotspots")


def differential(
    baseline: Mapping[tuple[str, ...], int], candidate: Mapping[tuple[str, ...], int]
) -> list[DiffEntry]:
    """Normalized per-prefix deltas over the union of both profiles."""
    raise NotImplementedError("TODO: implement differential")


def find_regressions(
    baseline: Mapping[tuple[str, ...], int],
    candidate: Mapping[tuple[str, ...], int],
    min_delta_percent_points: float = 0.0,
    top_n: int = 10,
) -> list[DiffEntry]:
    """Entries whose candidate share grew beyond the threshold, hottest first."""
    raise NotImplementedError("TODO: implement find_regressions")


def find_improvements(
    baseline: Mapping[tuple[str, ...], int],
    candidate: Mapping[tuple[str, ...], int],
    min_delta_percent_points: float = 0.0,
    top_n: int = 10,
) -> list[DiffEntry]:
    """Entries whose candidate share shrank beyond the threshold, biggest win first."""
    raise NotImplementedError("TODO: implement find_improvements")
