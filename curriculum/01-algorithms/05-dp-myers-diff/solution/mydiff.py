"""Lesson 01-05: DP edit distance & Myers O(ND) diff (solution)."""

from __future__ import annotations

from typing import Sequence, Tuple, TypeVar

T = TypeVar("T")

EditOp = Tuple[str, T]

__all__ = ["EditOp", "edit_distance", "myers_diff", "apply_diff", "unified_diff"]


def edit_distance(a: Sequence[T], b: Sequence[T]) -> int:
    """Indel edit distance between ``a`` and ``b``.

    Minimum deletions + insertions to turn ``a`` into ``b``, i.e.
    ``len(a) + len(b) - 2 * LCS(a, b)``. Substitution is *not* a
    primitive: it costs 2 (delete + insert).

    Space-optimised DP: only two rows of the LCS table are kept,
    and the shorter sequence indexes the columns, so memory is
    ``O(min(len(a), len(b)))`` and time is ``O(len(a) * len(b))``.
    """
    len_a, len_b = len(a), len(b)
    # LCS length is symmetric; put the shorter sequence in columns
    # so each row is as short as possible.
    if len_b > len_a:
        a, b = b, a
        len_a, len_b = len_b, len_a
    prev = [0] * (len_b + 1)
    for x in a:
        cur = [0] * (len_b + 1)
        for j, y in enumerate(b, start=1):
            if x == y:
                cur[j] = prev[j - 1] + 1
            else:
                cur[j] = prev[j] if prev[j] >= cur[j - 1] else cur[j - 1]
        prev = cur
    lcs = prev[len_b] if prev else 0
    return len_a + len_b - 2 * lcs


def myers_diff(a: Sequence[T], b: Sequence[T]) -> list[EditOp[T]]:
    """Minimal edit script from ``a`` to ``b`` via Myers' O(ND) algorithm.

    Draw the edit graph with ``a`` on the x-axis and ``b`` on the
    y-axis. A script is a path from ``(0, 0)`` to ``(N, M)``: right
    = delete, down = insert, diagonal (``"snake"``) = keep equal
    items. Diagonal ``k = x - y`` counts deletes minus inserts.

    For D = 0, 1, 2, ... (total non-keep edits) the algorithm finds,
    for every diagonal k reachable in D edits, the furthest x it can
    reach (the greedy furthest-reaching invariant: an optimal path
    with D edits and endpoint on k must come through the furthest
    predecessor on k-1 or k+1). The first D that reaches (N, M) is
    minimal. A snapshot of the V array is stored before each D so
    the path can be reconstructed by backtracking.
    """
    n, m = len(a), len(b)
    if n == 0:
        return [("insert", y) for y in b]
    if m == 0:
        return [("delete", x) for x in a]

    max_d = n + m
    offset = max_d
    v = [0] * (2 * max_d + 1)
    trace: list[list[int]] = []

    for d in range(max_d + 1):
        trace.append(list(v))  # V as it was *before* iteration d
        found = False
        for k in range(-d, d + 1, 2):
            if k == -d or (k != d and v[k - 1 + offset] < v[k + 1 + offset]):
                x = v[k + 1 + offset]  # down: insertion (y grows)
            else:
                x = v[k - 1 + offset] + 1  # right: deletion (x grows)
            y = x - k
            while x < n and y < m and a[x] == b[y]:
                x += 1
                y += 1
            v[k + offset] = x
            if x >= n and y >= m:
                found = True
                break
        if found:
            break

    # Backtrack through the snapshots, collecting ops in reverse.
    ops: list[EditOp[T]] = []
    x, y = n, m
    for d in range(len(trace) - 1, -1, -1):
        v_prev = trace[d]
        k = x - y
        if k == -d or (k != d and v_prev[k - 1 + offset] < v_prev[k + 1 + offset]):
            prev_k = k + 1  # arrived by a down (insertion) step
        else:
            prev_k = k - 1  # arrived by a right (deletion) step
        prev_x = v_prev[prev_k + offset]
        prev_y = prev_x - prev_k
        # Diagonal snake edges back to just after the D-th edit step.
        while x > prev_x and y > prev_y:
            ops.append(("keep", a[x - 1]))
            x -= 1
            y -= 1
        if d == 0:
            break
        if x == prev_x:
            # Down step: b[y-1] was inserted.
            ops.append(("insert", b[y - 1]))
            y -= 1
        else:
            # Right step: a[x-1] was deleted.
            ops.append(("delete", a[x - 1]))
            x -= 1
    ops.reverse()
    return ops


def apply_diff(a: Sequence[T], ops: Sequence[EditOp[T]]) -> list[T]:
    """Apply ``ops`` to ``a``, validating the script (see starter)."""
    src = list(a)
    out: list[T] = []
    idx = 0
    for op, item in ops:
        if op == "insert":
            out.append(item)
        elif op == "keep" or op == "delete":
            if idx >= len(src):
                raise ValueError(f"{op} past end of input: {item!r}")
            if src[idx] != item:
                raise ValueError(
                    f"{op} mismatch at {idx}: expected {src[idx]!r}, got {item!r}"
                )
            if op == "keep":
                out.append(item)
            idx += 1
        else:
            raise ValueError(f"unknown edit op: {op!r}")
    if idx != len(src):
        raise ValueError(f"leftover input items from index {idx}: {src[idx:]!r}")
    return out


def _range_text(start_1based_or_before: int, length: int) -> str:
    """Git hunk range: omit ``,len`` when ``len == 1`` (but not 0)."""
    if length == 1:
        return str(start_1based_or_before)
    return f"{start_1based_or_before},{length}"


def unified_diff(
    a: list[str],
    b: list[str],
    context: int = 3,
    fromfile: str = "a",
    tofile: str = "b",
) -> str:
    """Git-style unified diff (see starter).

    Rules: identical inputs -> ``""``; header ``--- {fromfile}`` /
    ``+++ {tofile}``; each hunk header ``@@ -s,len +s,len @@`` where
    ``,len`` is omitted iff ``len == 1`` and a 0-length range starts
    at the line *before* the range (so inserting into an empty file
    is ``-0,0``); body lines are prefixed ``' '``/``-``/``+``; hunks
    merge when the unchanged gap between changes is
    ``<= 2 * context``; context is clipped at the file edges.
    Within a change block deletions are printed before insertions,
    as Git does. Output always ends with a newline.
    """
    if context < 0:
        raise ValueError(f"context must be >= 0, got {context}")
    if a == b:
        return ""

    ops = myers_diff(a, b)
    change_idx = [i for i, (op, _item) in enumerate(ops) if op != "keep"]

    # Group change indices: merge while the keep-gap between
    # consecutive changes fits inside both sides' context.
    groups: list[tuple[int, int]] = []  # (first_change, last_change) in ops
    first = prev = change_idx[0]
    for idx in change_idx[1:]:
        if idx - prev - 1 <= 2 * context:
            prev = idx
        else:
            groups.append((first, prev))
            first = prev = idx
    groups.append((first, prev))

    prefix = {"keep": " ", "delete": "-", "insert": "+"}
    out_parts = [f"--- {fromfile}\n", f"+++ {tofile}\n"]
    for first_change, last_change in groups:
        lo = max(0, first_change - context)
        hi = min(len(ops), last_change + context + 1)  # exclusive
        hunk = ops[lo:hi]
        a_before = sum(1 for op, _i in ops[:lo] if op in ("keep", "delete"))
        b_before = sum(1 for op, _i in ops[:lo] if op in ("keep", "insert"))
        a_len = sum(1 for op, _i in hunk if op in ("keep", "delete"))
        b_len = sum(1 for op, _i in hunk if op in ("keep", "insert"))
        a_start = a_before + 1 if a_len > 0 else a_before
        b_start = b_before + 1 if b_len > 0 else b_before
        out_parts.append(
            f"@@ -{_range_text(a_start, a_len)} +{_range_text(b_start, b_len)} @@\n"
        )
        # Print each maximal non-keep block as deletions then
        # insertions (stable), matching Git's rendering.
        i = 0
        while i < len(hunk):
            op, item = hunk[i]
            if op == "keep":
                out_parts.append(f" {item}\n")
                i += 1
            else:
                block = []
                while i < len(hunk) and hunk[i][0] != "keep":
                    block.append(hunk[i])
                    i += 1
                for op2, item2 in [b_ for b_ in block if b_[0] == "delete"]:
                    out_parts.append(f"-{item2}\n")
                for op2, item2 in [b_ for b_ in block if b_[0] == "insert"]:
                    out_parts.append(f"+{item2}\n")
    return "".join(out_parts)
