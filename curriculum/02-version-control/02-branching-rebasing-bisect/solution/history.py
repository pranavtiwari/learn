"""Lesson 02-02 Reference Solution: Branching, Rebasing, Bisect & Recovery.

The commit history is modelled as a DAG:

    parents: dict[str, list[str]]   # commit_id -> parent ids (0, 1, or 2+)

All functions are pure: they never touch the filesystem and never
mutate their ``parents`` argument (except that ``apply_rebase``
returns a brand-new graph).
"""

from __future__ import annotations

import heapq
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
    seen: set[str] = set()
    stack = [tip]
    while stack:
        node = stack.pop()
        if node in seen:
            continue
        seen.add(node)
        stack.extend(parents.get(node, []))
    return seen


def is_ancestor(parents: dict[str, list[str]], anc: str, desc: str) -> bool:
    """Return True iff ``anc`` is ``desc`` itself or an ancestor of ``desc``.

    Equality counts as ancestry: ``is_ancestor(p, x, x)`` is True.
    """
    return anc in reachable(parents, desc)


def _depth(parents: dict[str, list[str]], node: str) -> int:
    """Longest path (in edges) from any root to ``node``; roots are 0."""
    memo: dict[str, int] = {}
    visiting: set[str] = set()

    def visit(n: str) -> int:
        if n in memo:
            return memo[n]
        if n in visiting:  # cycle guard; DAGs never hit this
            return 0
        visiting.add(n)
        ps = parents.get(n, [])
        d = 0 if not ps else 1 + max(visit(p) for p in ps)
        visiting.discard(n)
        memo[n] = d
        return d

    return visit(node)


def merge_base(parents: dict[str, list[str]], a: str, b: str) -> str | None:
    """Return the best common ancestor of ``a`` and ``b``, or None.

    A common ancestor is "best" when it is not a proper ancestor of
    any other common ancestor. If exactly one best candidate exists,
    return it. If several exist (criss-cross history), return the one
    with the greatest depth (longest path from a root), breaking ties
    by the smallest id lexicographically. Return None when ``a`` and
    ``b`` share no ancestor.
    """
    common = reachable(parents, a) & reachable(parents, b)
    if not common:
        return None

    reach = {c: reachable(parents, c) for c in common}
    best = [
        c
        for c in common
        if not any(c != d and c in reach[d] for d in common)
    ]
    if len(best) == 1:
        return best[0]

    # Criss-cross: greatest depth wins; ties -> smallest id.
    best_depth = max(_depth(parents, c) for c in best)
    return min(c for c in best if _depth(parents, c) == best_depth)


def _topo_order(parents: dict[str, list[str]], nodes: set[str]) -> list[str]:
    """Topological order of ``nodes`` (parents before children).

    Kahn's algorithm restricted to edges inside ``nodes``, breaking
    ties by sorted id (via a heap) so the result is deterministic.
    """
    indegree = {n: 0 for n in nodes}
    children: dict[str, list[str]] = {n: [] for n in nodes}
    for n in nodes:
        for p in parents.get(n, []):
            if p in nodes:
                indegree[n] += 1
                children[p].append(n)

    ready = [n for n in nodes if indegree[n] == 0]
    heapq.heapify(ready)
    order: list[str] = []
    while ready:
        n = heapq.heappop(ready)
        order.append(n)
        for child in children[n]:
            indegree[child] -= 1
            if indegree[child] == 0:
                heapq.heappush(ready, child)
    return order


def rebase_plan(parents: dict[str, list[str]], tip: str, onto: str) -> list[str]:
    """List the commits to replay when rebasing ``tip`` onto ``onto``.

    The plan is ``reachable(tip) - reachable(onto)`` in topological
    order (parents before children), with deterministic Kahn
    tie-breaking by sorted id. Empty when ``tip`` is already an
    ancestor of ``onto``.
    """
    return _topo_order(
        parents, reachable(parents, tip) - reachable(parents, onto)
    )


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
    new_graph = {k: list(v) for k, v in parents.items()}
    prev = onto
    for old in rebase_plan(parents, tip, onto):
        new_id = f"{old}{suffix}"
        new_graph[new_id] = [prev]
        prev = new_id
    return new_graph, prev


def bisect_first_bad(items: Sequence[T], is_bad: Callable[[T], bool]) -> int | None:
    """Binary-search the index of the first ``True`` in ``items``.

    ``is_bad`` values are assumed to look like ``False* True*`` (some
    goods, then some bads). Returns the index of the first bad item,
    or None if there is none. Uses O(log n) evaluations of ``is_bad``.

    Invariant: indices ``< lo`` are known good, indices ``>= hi`` are
    known bad (``hi == n`` is a virtual sentinel meaning "not yet
    known"). The interval ``[lo, hi)`` strictly shrinks each step.
    """
    n = len(items)
    lo, hi = 0, n
    while lo < hi:
        mid = (lo + hi) // 2
        if is_bad(items[mid]):
            hi = mid
        else:
            lo = mid + 1
    return lo if lo < n else None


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
    candidates = _topo_order(
        parents, reachable(parents, bad) - reachable(parents, good)
    )
    idx = bisect_first_bad(candidates, is_bad_commit)
    return candidates[idx] if idx is not None else None


class Reflog:
    """An append-only log of ref movements, like Git's reflog."""

    def __init__(self) -> None:
        self._entries: list[ReflogEntry] = []

    def record(self, ref: str, old: str | None, new: str) -> None:
        """Append an entry for ``ref`` moving from ``old`` to ``new``."""
        self._entries.append(
            ReflogEntry(ref=ref, old=old, new=new, seq=len(self._entries))
        )

    def entries(self, ref: str | None = None) -> list[ReflogEntry]:
        """Return copies of all entries, optionally filtered to ``ref``."""
        return [
            ReflogEntry(ref=e.ref, old=e.old, new=e.new, seq=e.seq)
            for e in self._entries
            if ref is None or e.ref == ref
        ]

    def latest(self, ref: str) -> str | None:
        """Return the newest ``new`` value recorded for ``ref``, or None."""
        for e in reversed(self._entries):
            if e.ref == ref:
                return e.new
        return None

    def recoverable(
        self, parents: dict[str, list[str]], refs: dict[str, str]
    ) -> set[str]:
        """Return dangling-but-recoverable commits.

        These are commits reachable from the ``new`` value of some
        reflog entry but not reachable from any current ref tip in
        ``refs`` -- exactly what ``git reflog`` lets you rescue after
        a bad ``reset --hard``.
        """
        from_reflog: set[str] = set()
        for e in self._entries:
            from_reflog |= reachable(parents, e.new)
        from_refs: set[str] = set()
        for tip in refs.values():
            from_refs |= reachable(parents, tip)
        return from_reflog - from_refs
