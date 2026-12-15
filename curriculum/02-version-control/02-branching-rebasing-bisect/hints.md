# Hints for 02-02: Branching, Rebasing, Bisect & History Recovery

## Level 1 — Reachability First
Almost everything reduces to one traversal. Implement a stack-based DFS for `reachable`:
```python
seen, stack = set(), [tip]
while stack:
    node = stack.pop()
    if node in seen:
        continue
    seen.add(node)
    stack.extend(parents.get(node, []))   # .get => unknown ids are parentless
```
Then `is_ancestor(p, anc, desc)` is just `anc in reachable(p, desc)` (equality included), and `merge_base` starts with `reachable(a) & reachable(b)`.

## Level 2 — Best Common Ancestors & Topological Plans
For `merge_base`, a common ancestor `c` is *not* best if some other common ancestor `d` has `c` in its reachable set (and `c != d`). Cache one reachable-set per common ancestor so the check is cheap. If several best candidates remain, the depth of a node is `0` with no parents, else `1 + max(depth(parent))` (memoised); greatest depth wins, smallest id breaks ties.
For `rebase_plan`, run Kahn's algorithm on `reachable(tip) - reachable(onto)`: indegree counts only parents *inside* the set, and a heap of ready ids gives the sorted-id tie-break for free. `apply_rebase` then just chains `f"{old}{suffix}"` nodes onto `onto`, `prev`, `prev`, … in a copied graph.

## Level 3 — Bisect Invariant & Reflog Arithmetic
`bisect_first_bad` keeps `[0, lo)` known-good and `[hi, n)` known-bad (`hi == n` is the "unknown" sentinel): probe `mid = (lo + hi) // 2`, set `hi = mid` if bad else `lo = mid + 1`; when `lo == hi`, return `lo` if `lo < n` else `None`. Don't waste an extra probe checking the last element — the sentinel already handles "none bad". `bisect_commits` is that search over the topological linearisation of `reachable(bad) - reachable(good)`.
For `Reflog`, `seq` is just `len(self._entries)` at append time, and `recoverable` is pure set subtraction: union `reachable(entry.new)` over all entries, minus union `reachable(tip)` over `refs.values()`.
