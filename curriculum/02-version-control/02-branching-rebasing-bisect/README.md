# Lesson 02-02: Branching, Rebasing, Bisect & History Recovery

**Track:** `02-version-control` | **Difficulty:** L1 (Foundations) | **Language:** Python | **Est. Time:** 60 min | **Prerequisites:** 02-01 (Git Internals)

---

## 1. Why This Matters

In 02-01 you built Git's object store: immutable blobs, trees, and commits linked into a Merkle DAG. But a DAG you can only *write* is half a version-control system. The day-to-day power of Git lives in operations that *reason about the shape of that DAG*:

- **Branches** are just movable pointers to commits — branching is free because it copies nothing.
- **Merge bases** decide where two branches diverged, which is the foundation of every three-way merge.
- **Rebase** is replay: take the commits on one side of the DAG and re-apply them, one parent-link at a time, on top of another tip.
- **`git bisect`** turns "the tests broke sometime this week" into ~log₂(n) test runs instead of n.
- **The reflog** is a safety net: a journal of where every ref used to point, so a botched `reset --hard` is recoverable instead of data loss.

This lesson implements all of those directly on the commit DAG, with no filesystem involved. If you understand these five operations on a `dict[str, list[str]]`, you understand what the real commands are doing underneath.

---

## 2. Core Mental Model

### The DAG Model (Recap from 02-01)

Forget trees and blobs for now — only the commit graph matters. A history is:

```python
parents: dict[str, list[str]]   # commit_id -> parent ids
```

- A **root commit** maps to `[]` (no parents).
- A normal commit maps to `[parent]`.
- A **merge commit** maps to `[p1, p2]` (first parent = the branch you were on, second = the branch you merged in).
- Edge direction: child → parent ("this commit was built on top of …"). Walking parents from a tip gives you *ancestry*; everything reachable that way is the tip's past.

Two primitives unlock everything else:

- `reachable(parents, tip)` — `tip` plus all its ancestors (a DFS/BFS following parent edges). Absent ids are treated liberally as parentless nodes, so partial graphs never crash the traversal.
- `is_ancestor(parents, anc, desc)` — `anc in reachable(parents, desc)`. Equality counts: a commit is its own ancestor. (`desc` in the graph-theory sense of "descendant" means "you can walk from `desc` back to `anc`".)

### Merge Base: The Lowest Common Ancestor

When Git merges branch B into branch A, it needs a *base*: the last commit both sides share, so it can diff base→A, base→B, and three-way-merge the two diffs. That base is the **merge base**.

Algorithm:

1. Compute the common ancestors: `reachable(a) ∩ reachable(b)`.
2. Keep only the **best** candidates — common ancestors that are not a *proper* ancestor of any other common ancestor. (If X is an ancestor of common ancestor Y, X is "higher up" and strictly worse as a base.)
3. Normally exactly one best candidate survives. In **criss-cross** histories (both branches merged each other), two can survive. The deterministic tie-break in this lesson: pick the candidate with the greatest **depth** (longest path from a root), then the smallest id lexicographically.
4. No common ancestor at all (unrelated roots) → `None`.

```text
        M (merge)
       / \
     A2   B2
     |   /
     A  B
      \ /
       O        merge_base(A2, B2) = O
                merge_base(M, B2)  = B2
```

### Rebase as Replay

`git rebase onto tip` is a plan-then-replay, never a pointer trick:

1. **Plan:** the commits to move are `reachable(tip) - reachable(onto)` — everything in tip's past that isn't already in onto's past. Order them topologically (parents before children) with Kahn's algorithm, breaking ties by sorted id so the plan is deterministic. If `tip` is already an ancestor of `onto`, the plan is empty.
2. **Replay:** create fresh commits `old + suffix` (real Git re-hashes; we just suffix the id), chaining each new commit's single parent to the previous replayed commit, starting from `onto` itself. The old commits stay in the graph untouched — rebasing *copies history onto a new base*, it does not delete anything.

This is also **cherry-picking** in miniature: replaying a single commit onto a new parent is the degenerate plan of length 1.

> **Safety rule:** never rebase published history. Rewriting commits that other people have already based work on forces everyone else into manual recovery. Rebase is for your *private, unpushed* branch commits; once shared, merge instead. (The reflog below is your parachute when you learn this the hard way.)

### Bisect: Binary Search over History

`git bisect run <test>` assumes the history is monotonic: a run of **good** commits, then a run of **bad** ones, with exactly one transition — the first bad commit is the regression. Binary search exploits that invariant:

```text
invariant:  [0, lo) all good   ...   [hi, n) all bad   (hi == n means "unknown yet")
pick mid = (lo + hi) // 2
  test(mid) bad  -> hi = mid     (first bad is at or before mid)
  test(mid) good -> lo = mid + 1 (first bad is strictly after mid)
stop when lo == hi;  answer is lo, or None if lo == n (nothing bad)
```

Cost: ⌈log₂ n⌉ test evaluations. 1,000 commits → ~10 runs instead of 1,000.

For a **branched** history, `bisect_commits` linearises the candidate range `reachable(bad) - reachable(good)` into topological order (parents before children) and binary-searches that list. This is correct exactly when the linearisation preserves the good\*/bad\* invariant — true for linear history, and for branched history where the bug arrived on one branch and every commit after its introduction (in topo order) is bad.

### Reflog: Reachability-Based Recovery

Every time a ref (branch, `HEAD`) moves, Git appends a reflog entry `(ref, old, new, seq)`. Refs are the GC roots: anything reachable from a live ref survives; everything else is eventually pruned. But a commit that was the tip a minute ago is still *reachable from a reflog entry* even after the ref moved away — "dangling" until the reflog itself expires.

So recovery is pure set arithmetic:

```text
recoverable = (∪ reachable(entry.new) for every reflog entry)
            − (∪ reachable(tip)       for every current ref tip)
```

After a mistaken `reset --hard`, the lost commits show up in this difference, and `git reset --hard <lost-tip>` (found via `git reflog`) brings them back. Your `Reflog.recoverable` computes exactly that set.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 02-02
```

Open `work/02-02/history.py`. The graph type everywhere is `dict[str, list[str]]` (`commit_id -> parent ids`). All functions are pure — no filesystem, no mutation of the input graph. Implement:

1. `reachable(parents, tip)` — `tip` + all ancestors; unknown tips/parents are parentless nodes.
2. `is_ancestor(parents, anc, desc)` — membership in `reachable(desc)`; equality is True.
3. `merge_base(parents, a, b)` — best common ancestor per §2 (greatest depth, then smallest id, on criss-cross ties); `None` if unrelated.
4. `rebase_plan(parents, tip, onto)` — `reachable(tip) - reachable(onto)` in topological order, Kahn with sorted-id tie-breaking.
5. `apply_rebase(parents, tip, onto, suffix="-rebased")` — replay the plan linearly onto `onto` in a *copy* of the graph; return `(new_graph, new_tip)`, or `onto` when the plan is empty.
6. `bisect_first_bad(items, is_bad)` — first `True` index in a `False* True*` sequence, `None` if none, in O(log n) evaluations.
7. `bisect_commits(parents, good, bad, is_bad_commit)` — linearise `reachable(bad) - reachable(good)` topologically and return the first bad commit (assumes `good` is good).
8. `Reflog` with the exported frozen dataclass `ReflogEntry(ref, old, new, seq)`:
   - `record(ref, old, new)` — append with the next monotonic `seq` (starting at 0).
   - `entries(ref=None)` — copies of all entries, optionally filtered by ref.
   - `latest(ref)` — newest `new` for a ref, or `None`.
   - `recoverable(parents, refs)` — reflog-reachable minus ref-reachable commits.

Run the automated test suite:

```bash
./learn test 02-02
```

---

## 4. Further Reading

- *Pro Git* (Chacon & Straub), Chapter 3: *Git Branching* — merge bases, rebasing, and the golden rule of rebasing.
- *Pro Git*, Chapter 5: *Distributed Git* — how rewritten history interacts with collaborators.
- `git help merge-base`, `git help rebase`, `git help bisect`, and `git help reflog` — the manual pages for the real commands this lesson models.
