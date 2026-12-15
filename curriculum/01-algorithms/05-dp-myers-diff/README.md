# Lesson 01-05: Dynamic Programming & Myers Diff Algorithm

**Track:** `01-algorithms` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 75 min
**Prerequisite:** 01-01

---

## 1. Why This Matters

Every `git diff`, code-review tool, and file-sync protocol answers the same question: *given two versions of a sequence, what is the smallest set of edits that turns one into the other?* The answer — a **shortest edit script** — drives patch formats, merge bases, delta encoding in packfiles, and even sequence alignment in bioinformatics.

Two classic formulations compute it. **Dynamic programming** fills an `O(N*M)` table with the edit-distance recurrence; simple, but it pays full price even when the files differ by one line. **Myers' algorithm** (1986) instead searches by increasing edit count `D`, costing `O((N+M)*D)` — near-linear when files are *similar*, which is exactly the case for successive versions of a file. That is why Git's default diff (xdiff) is Myers-based, and why your `git diff` on a one-line change is effectively instant on a million-line file.

---

## 2. Core Mental Model

### 2.1 Sequences as paths in the edit graph

Place old sequence `a` (length `N`) on the x-axis and new sequence `b` (length `M`) on the y-axis. An edit script is a path from `(0, 0)` to `(N, M)`:

- **right** `(x+1, y)` — delete `a[x]`
- **down** `(x, y+1)` — insert `b[y]`
- **diagonal** `(x+1, y+1)` — keep, allowed only when `a[x] == b[y]` (a free "snake")

```text
        b:    "b"      "x"      "c"
              y=0  ──► y=1 ──► y=2 ──► y=3        a = "abc"
   x=0  (0,0) ──╲
                  ╲ snake (diag)   delete = right
   x=1  (1,0) ────►(1,1)          insert = down
                        │  down = insert "x"
   x=2  (2,0)      (2,1) ──╲
                             ╲ snake
   x=3  (3,0)      (3,1)    (3,2) ──► (3,3)
                                  delete "b"? no: path goes
   diagonal k = x - y  (deletes - inserts so far)
   k=0 main diagonal;  k>0 below it;  k<0 above it
```

Reading one shortest path from `(0,0)` to `(N,M)` gives `keep`/`delete`/`insert` ops in order. The `keep` ops on any shortest path form a **longest common subsequence (LCS)**, and `deletes + inserts = N + M - 2*|LCS|`.

### 2.2 The DP view: recurrence and its indel distance

For alignment DP, define `d[i][j]` = indel distance between `a[:i]` and `b[:j]`:

```text
d[0][j] = j            (insert all of b[:j])
d[i][0] = i            (delete all of a[:i])
d[i][j] = d[i-1][j-1]          if a[i-1] == b[j-1]   (keep)
        = 1 + min(d[i-1][j],   delete a[i-1]
                  d[i][j-1])   insert b[j-1]
```

There is **no substitution primitive** in this lesson: replacing an item costs 2 (delete + insert), so `edit_distance("abc", "axc") == 2` and `edit_distance("kitten", "sitting") == 5` (LCS `"ittn"`, 4 long: `6+7-2*4`), not the familiar unit-substitution Levenshtein 3. Keeping only two rows — over the *shorter* sequence, by symmetry — gives `O(min(N,M))` space. DP is the clean reference oracle: correct by construction, and what you validate Myers against.

### 2.3 Myers: greedy furthest-reaching search by edit count D

Instead of all `N*M` cells, Myers expands paths with exactly `D = 0, 1, 2, ...` non-diagonal edits, diagonal by diagonal. For diagonal `k = x - y`, store in array `V[k]` the **furthest x** reachable on that diagonal with the current `D`. Invariant (the greedy furthest-reaching property): to extend to diagonal `k` with one more edit, the best predecessor is whichever of `V[k-1]` (delete, step right) or `V[k+1]` (insert, step down) reaches further — then follow the snake of free keeps as far as possible. The first `D` for which `V[k] = N` with `y = N - k = M` is optimal, because every smaller `D` was exhausted. Total work `O((N+M)*D)`, tiny when the inputs are similar.

To recover the actual script, **snapshot `V` before each `D` iteration** (the trace), then backtrack from `(N, M)`: at step `D`, consult the snapshot to learn whether the path arrived via a delete or an insert, emit the snake's keeps in reverse, emit that one edit, and continue from the predecessor point. Reverse the collected ops.

### 2.4 DP vs. Myers tradeoff

| | DP (this lesson) | Myers O(ND) |
|---|---|---|
| Time | `O(N*M)` always | `O((N+M)*D)`; fast when similar |
| Space | `O(min(N,M))` for distance only | `O(N+M)` per snapshot, `O(D*(N+M))` trace |
| Output | distance only (script needs full table) | minimal script directly |
| Best for | small inputs, distance oracle, teaching | large near-identical files (real diffs) |

### 2.5 Unified diff format

`unified_diff` renders a script as Git hunks:

- Identical inputs → `""` (no header at all). Otherwise first lines are `--- {fromfile}` and `+++ {tofile}`.
- Each hunk starts `@@ -{start},{len} +{start},{len} @@`. Starts are 1-based; `,len` is **omitted iff `len == 1`** (but kept for 0). A 0-length range starts at the line *before* the range, so inserting into an empty file is `@@ -0,0 +1 @@`.
- Body lines are prefixed `' '` (context/keep), `-` (delete), `+` (insert); within a change block deletions print before insertions, as Git does.
- Each change is shown with `context` unchanged lines on both sides, clipped at file edges. Hunks **merge** when the unchanged gap between changes is `<= 2*context`; otherwise they are separate hunks.
- The output ends with a trailing newline.

Edge cases to honour: empty inputs, pure insertions/deletions, changes at the first/last line (context clipping), and `apply_diff` rejecting scripts whose `keep`/`delete` item does not match the next unconsumed item of `a`, that run past its end, or that leave items unconsumed (`ValueError`).

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 01-05
```

Open `work/01-05/mydiff.py` and implement, generically over any `Sequence[T]` of hashable items (stdlib only; **do not use `difflib`**):

1. **`EditOp`** — alias for `tuple[str, T]` with op `"keep" | "delete" | "insert"`.
2. **`edit_distance(a, b) -> int`** — indel distance via a space-optimised two-row DP over the shorter sequence: `len(a) + len(b) - 2*LCS(a, b)`; substitution costs 2.
3. **`myers_diff(a, b) -> list[EditOp]`** — minimal script via Myers' furthest-reaching `V`-array search with trace snapshots and backtracking. Applying it to `a` yields `b`; `keeps == |LCS|`; `deletes + inserts == edit_distance(a, b)`.
4. **`apply_diff(a, ops) -> list`** — replay a script with validation: `keep`/`delete` must consume the next item of `a` and equal it; raise `ValueError` on mismatch, unknown op, overrunning `a`, or leftover items.
5. **`unified_diff(a: list[str], b: list[str], context=3, fromfile="a", tofile="b") -> str`** — Git-style output per §2.5 (identical → `""`, `,len` omitted iff 1, 0-length ranges start at the preceding line, hunks merge when gap `<= 2*context`, trailing newline).

Run the test suite:

```bash
./learn test 01-05
```

The suite checks known distances, seeded randomized consistency of Myers vs. a brute-force LCS oracle, `apply_diff` error cases, and exact unified-diff strings (context clipping, insertion-only counts, two-hunk splits, `-0,0`).

---

## 4. Further Reading

- Eugene W. Myers, "An O(ND) Algorithm and Its Variations" (1986) — the original paper: edit graph, furthest-reaching diagonals, and the linear-space refinement.
- `git-diff` documentation (git-scm.com/docs/git-diff) — unified format rules, hunk headers, and the `-U<n>` context option your renderer mirrors.
- Thomas H. Cormen et al., *Introduction to Algorithms* (CLRS), Chapter 15 — DP for LCS/edit distance; the recurrence your `edit_distance` optimises.
- James Coglan, "The Myers diff algorithm" (blog.jcoglan.com) — an interactive walkthrough of the `V` array and trace backtracking implemented here.
