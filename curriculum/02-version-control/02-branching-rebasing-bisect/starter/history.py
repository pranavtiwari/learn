"""Lesson 02-02: Branching, Rebasing, Bisect & History Recovery.

The commit history is modelled as a DAG:

    parents: dict[str, list[str]]   # commit_id -> parent ids (0, 1, or 2+)

All functions are pure: they never touch the filesystem and never
mutate their ``parents`` argument (except that ``apply_rebase``
returns a brand-new graph).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Sequence, TypeVar

T = TypeVar("T")


@dataclass(frozen=True)
class ReflogEntry:
    """One immutable reflog record."""

    ref: str
    old: str | None
    new: str
    seq: int


def reachable(parents: dict[str, list[str]], tip: str) -> set[str]:
    """Return ``tip`` plus all of its ancestors.

    Liberal about missing nodes: an unknown ``tip`` is treated as a
    parentless node (the result is ``{tip}``), and a parent id that
    is referenced but is not a key of ``parents`` is treated as a
    parentless node too.
    """
    raise NotImplementedError("TODO: implement reachable")


def is_ancestor(parents: dict[str, list[str]], anc: str, desc: str) -> bool:
    """Return True iff ``anc`` is ``desc`` itself or an ancestor of ``desc``.

    Equality counts as ancestry: ``is_ancestor(p, x, x)`` is True.
    """
    raise NotImplementedError("TODO: implement is_ancestor")


def merge_base(
    parents: dict[str, list[str]], a: str, b: str
) -> str | None:
    """Return the best common ancestor of ``a`` and ``b``, or None.

    A common ancestor is "best" when it is not a proper ancestor of
    any other common ancestor. If exactly one best candidate exists,
    return it. If several exist (criss-cross history), return the one
    with the greatest depth (longest path from a root), breaking ties
    by the smallest id lexicographically. Return None when ``a`` and
    ``b`` share no ancestor.
    """
    raise NotImplementedError("TODO: implement merge_base")


def rebase_plan(
    parents: dict[str, list[str]], tip: str, onto: str
) -> list[str]:
    """List the commits to replay when rebasing ``tip`` onto ``onto``.

    The plan is ``reachable(tip) - reachable(onto)`` in topological
    order (parents before children), with deterministic Kahn
    tie-breaking by sorted id. Empty when ``tip`` is already an
    ancestor of ``onto``.
    """
    raise NotImplementedError("TODO: implement rebase_plan")


def apply_rebase(
    parents: dict[str, list[str]],
    tip: str,
    onto: str,
    suffix: str = "-rebased",
) -> tuple[dict[str, list[str]], str]:
    """Replay ``rebase_plan(parents, tip, onto)`` linearly onto ``onto``.

    Each replayed commit ``old`` becomes a new commit ``f"{old}{suffix}"``
    whose only parent is the previous replayed commit (or ``onto`` for
    the first one). Returns ``(new_graph, new_tip)`` where ``new_tip``
    is the last replayed id, or ``onto`` when the plan is empty. The
    original graph is left unmodified.
    """
    raise NotImplementedError("TODO: implement apply_rebase")


def bisect_first_bad(items: Sequence[T], is_bad: Callable[[T], bool]) -> int | None:
    """Binary-search the index of the first ``True`` in ``items``.

    ``is_bad`` values are assumed to look like ``False* True*`` (some
    goods, then some bads). Returns the index of the first bad item,
    or None if there is none. Uses O(log n) evaluations of ``is_bad``.
    """
    raise NotImplementedError("TODO: implement bisect_first_bad")


def bisect_commits(
    parents: dict[str, list[str]],
    good: str,
    bad: str,
    is_bad_commit: Callable[[str], bool],
) -> str | None:
    """Find the first bad commit in ``reachable(bad) - reachable(good)``.

    The candidate range is linearised in topological order (parents
    before children) and searched with :func:`bisect_first_bad`.
    Assumes ``good`` itself is good. Returns the first bad commit id,
    or None if no commit in the range is bad.
    """
    raise NotImplementedError("TODO: implement bisect_commits")


class Reflog:
    """An append-only log of ref movements, like Git's reflog."""

    def __init__(self) -> None:
        self._entries: list[ReflogEntry] = []

    def record(self, ref: str, old: str | None, new: str) -> None:
        """Append an entry for ``ref`` moving from ``old`` to ``new``."""
        raise NotImplementedError("TODO: implement record")

    def entries(self, ref: str | None = None) -> list[ReflogEntry]:
        """Return copies of all entries, optionally filtered to ``ref``."""
        raise NotImplementedError("TODO: implement entries")

    def latest(self, ref: str) -> str | None:
        """Return the newest ``new`` value recorded for ``ref``, or None."""
        raise NotImplementedError("TODO: implement latest")

    def recoverable(
        self, parents: dict[str, list[str]], refs: dict[str, str]
    ) -> set[str]:
        """Return dangling-but-recoverable commits.

        These are commits reachable from the ``new`` value of some
        reflog entry but not reachable from any current ref tip in
        ``refs`` -- exactly what ``git reflog`` lets you rescue after
        a bad ``reset --hard``.
        """
        raise NotImplementedError("TODO: implement recoverable")
