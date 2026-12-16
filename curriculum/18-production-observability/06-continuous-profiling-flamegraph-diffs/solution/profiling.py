"""Lesson 18-06: folded-stack profiles and differential flamegraphs."""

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
    """Parse folded-stack text; blank/`#` lines skipped, duplicates summed.

    Raises ``ValueError`` for a missing/non-integer/non-positive count or
    an empty frame in any stack.
    """
    profile: Profile = {}
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        stack_part, sep, count_part = line.rpartition(" ")
        if not sep:
            raise ValueError(f"line {lineno}: missing sample count")
        try:
            count = int(count_part)
        except ValueError:
            raise ValueError(f"line {lineno}: bad sample count {count_part!r}") from None
        frames = tuple(frame.strip() for frame in stack_part.split(";"))
        if count <= 0:
            raise ValueError(f"line {lineno}: sample count must be positive")
        if not all(frames):
            raise ValueError(f"line {lineno}: empty frame in stack")
        profile[frames] = profile.get(frames, 0) + count
    return profile


def _is_valid_count(count: object, *, allow_zero: bool = False) -> bool:
    if not isinstance(count, int) or isinstance(count, bool):
        return False
    return count >= 0 if allow_zero else count > 0


def _validate_profile(profile: Mapping[tuple[str, ...], int]) -> None:
    for stack, count in profile.items():
        if not stack or any(
            not isinstance(f, str) or not f.strip() or ";" in f or "\n" in f or "\r" in f
            for f in stack
        ):
            raise ValueError(f"invalid stack path {stack!r}")
        if not _is_valid_count(count, allow_zero=False):
            raise ValueError(f"sample count for {stack!r} must be a positive int")


def to_folded(profile: Mapping[tuple[str, ...], int]) -> str:
    """Serialize a profile to folded text, stacks sorted lexicographically.

    Raises ``ValueError`` for invalid/empty frames (or frames with ``;``/newlines)
    or non-positive / non-integer counts.
    """
    _validate_profile(profile)
    lines = [f"{';'.join(stack)} {profile[stack]}" for stack in sorted(profile)]
    return "\n".join(lines) + ("\n" if lines else "")


def total_samples(profile: Mapping[tuple[str, ...], int]) -> int:
    """Sum of all leaf sample counts."""
    _validate_profile(profile)
    return sum(profile.values())


def combine_profiles(a: Mapping[tuple[str, ...], int], b: Mapping[tuple[str, ...], int]) -> Profile:
    """Sum two profiles stack-by-stack."""
    _validate_profile(a)
    _validate_profile(b)
    out: Profile = dict(a)
    for stack, count in b.items():
        out[stack] = out.get(stack, 0) + count
    return out


def inclusive_counts(profile: Mapping[tuple[str, ...], int]) -> Profile:
    """Attribute each stack's samples to every prefix of the stack."""
    out: Profile = {}
    for stack, count in profile.items():
        for k in range(1, len(stack) + 1):
            prefix = stack[:k]
            out[prefix] = out.get(prefix, 0) + count
    return out


def self_counts(profile: Mapping[tuple[str, ...], int]) -> Profile:
    """Leaf-only attribution: a copy of the profile itself."""
    return dict(profile)


def hotspots(
    profile: Mapping[tuple[str, ...], int], top_n: int = 10, by: str = "self"
) -> list[Hotspot]:
    """Top paths by samples; ``by`` is ``"self"`` or ``"inclusive"``.

    Percentages are shares of the profile's total samples. Ties break
    by path. ``top_n == 0`` returns ``[]``; an empty profile returns ``[]``.
    """
    if by not in ("self", "inclusive"):
        raise ValueError(f'by must be "self" or "inclusive", got {by!r}')
    if top_n < 0:
        raise ValueError(f"top_n must be >= 0, got {top_n}")
    total = total_samples(profile)
    if total <= 0 or top_n == 0:
        return []
    counts = inclusive_counts(profile) if by == "inclusive" else self_counts(profile)
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return [
        Hotspot(path=path, samples=count, percent=count / total * 100.0)
        for path, count in ranked[:top_n]
    ]


def differential(
    baseline: Mapping[tuple[str, ...], int], candidate: Mapping[tuple[str, ...], int]
) -> list[DiffEntry]:
    """Normalized per-prefix deltas over the union of both profiles.

    Both totals must be positive. Entries sort by ``|delta|`` descending,
    then path.
    """
    base_total = total_samples(baseline)
    cand_total = total_samples(candidate)
    if base_total <= 0 or cand_total <= 0:
        raise ValueError("differential requires positive totals on both sides")
    base_inc = inclusive_counts(baseline)
    cand_inc = inclusive_counts(candidate)
    entries: list[DiffEntry] = []
    for path in set(base_inc) | set(cand_inc):
        base_samples = base_inc.get(path, 0)
        cand_samples = cand_inc.get(path, 0)
        base_pct = base_samples / base_total * 100.0
        cand_pct = cand_samples / cand_total * 100.0
        entries.append(
            DiffEntry(
                path=path,
                baseline_samples=base_samples,
                candidate_samples=cand_samples,
                baseline_percent=base_pct,
                candidate_percent=cand_pct,
                delta_percent_points=cand_pct - base_pct,
            )
        )
    entries.sort(key=lambda e: (-abs(e.delta_percent_points), e.path))
    return entries


def _check_query_args(top_n: int, min_delta_percent_points: float) -> None:
    if top_n < 0:
        raise ValueError(f"top_n must be >= 0, got {top_n}")
    if min_delta_percent_points < 0:
        raise ValueError(
            f"min_delta_percent_points must be >= 0, got {min_delta_percent_points}"
        )


def find_regressions(
    baseline: Mapping[tuple[str, ...], int],
    candidate: Mapping[tuple[str, ...], int],
    min_delta_percent_points: float = 0.0,
    top_n: int = 10,
) -> list[DiffEntry]:
    """Entries whose candidate share grew beyond the threshold, hottest first."""
    _check_query_args(top_n, min_delta_percent_points)
    entries = [
        e
        for e in differential(baseline, candidate)
        if e.delta_percent_points > min_delta_percent_points
    ]
    entries.sort(key=lambda e: (-e.delta_percent_points, e.path))
    return entries[:top_n]


def find_improvements(
    baseline: Mapping[tuple[str, ...], int],
    candidate: Mapping[tuple[str, ...], int],
    min_delta_percent_points: float = 0.0,
    top_n: int = 10,
) -> list[DiffEntry]:
    """Entries whose candidate share shrank beyond the threshold, biggest win first."""
    _check_query_args(top_n, min_delta_percent_points)
    entries = [
        e
        for e in differential(baseline, candidate)
        if e.delta_percent_points < -min_delta_percent_points
    ]
    entries.sort(key=lambda e: (e.delta_percent_points, e.path))
    return entries[:top_n]
