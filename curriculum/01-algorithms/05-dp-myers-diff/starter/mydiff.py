"""Lesson 01-05: DP edit distance & Myers O(ND) diff (starter)."""

from __future__ import annotations

from typing import Sequence, Tuple, TypeVar

T = TypeVar("T")

EditOp = Tuple[str, T]

__all__ = ["EditOp", "edit_distance", "myers_diff", "apply_diff", "unified_diff"]


def edit_distance(a: Sequence[T], b: Sequence[T]) -> int:
    """Indel edit distance between ``a`` and ``b``.

    The minimum number of deletions from ``a`` plus insertions into
    ``a`` needed to turn ``a`` into ``b``; equivalently
    ``len(a) + len(b) - 2 * LCS(a, b)``. A substitution costs 2
    (one delete plus one insert), not 1.
    """
    raise NotImplementedError("TODO: implement edit_distance")


def myers_diff(a: Sequence[T], b: Sequence[T]) -> list[EditOp[T]]:
    """Return a minimal edit script turning ``a`` into ``b``.

    Each op is ``("keep", item)``, ``("delete", item)``, or
    ``("insert", item)``. Applying the script to ``a`` yields
    ``b``; the number of ``keep`` ops equals the LCS length and
    ``deletes + inserts == edit_distance(a, b)``.
    """
    raise NotImplementedError("TODO: implement myers_diff")


def apply_diff(a: Sequence[T], ops: Sequence[EditOp[T]]) -> list[T]:
    """Apply ``ops`` to ``a`` and return the resulting list.

    ``keep``/``delete`` consume the next item of ``a`` (which must
    equal the op's item); ``insert`` emits its item without
    consuming. Raises ``ValueError`` on a mismatch, an unknown op,
    running past the end of ``a``, or leftover items of ``a``.
    """
    raise NotImplementedError("TODO: implement apply_diff")


def unified_diff(
    a: list[str],
    b: list[str],
    context: int = 3,
    fromfile: str = "a",
    tofile: str = "b",
) -> str:
    """Return a Git-style unified diff of line lists ``a`` and ``b``.

    Returns ``""`` when ``a == b``. Otherwise returns the
    ``---``/``+++`` header followed by hunks with ``context``
    unchanged lines around each change.
    """
    raise NotImplementedError("TODO: implement unified_diff")
