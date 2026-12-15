# Hints for 01-05: Dynamic Programming & Myers Diff Algorithm

## Level 1 — Edit Graph, Diagonals, and the Indel Distance

Think of `a` on the x-axis and `b` on the y-axis. A script is a path
from `(0, 0)` to `(N, M)`: right = delete, down = insert, diagonal
snake = keep equal items for free. Diagonal `k = x - y` is
(deletes − inserts) along the path so far.

For `edit_distance` there is no substitution primitive: a changed
item costs 2. So the distance is `len(a) + len(b) - 2 * LCS(a, b)`.
Compute the LCS length with two DP rows only, and put the *shorter*
sequence in the columns (LCS is symmetric) to minimise row width.

For Myers, the state per diagonal `k` is a single number `V[k]`: the
furthest `x` reachable on `k` using the current number `D` of edits.
Everything else is bookkeeping around that array.

## Level 2 — Furthest-Reaching Step and Trace Backtracking

For `D = 0, 1, 2, ...`, for each `k` in `-D, -D+2, ..., D`:

```python
if k == -D or (k != D and V[k-1] < V[k+1]):
    x = V[k+1]        # down step: an insertion, y = x - k grows
else:
    x = V[k-1] + 1    # right step: a deletion, x grows
y = x - k
while x < N and y < M and a[x] == b[y]:   # the snake: free keeps
    x += 1; y += 1
V[k] = x
```

Stop at the first `D` reaching `(N, M)` — all smaller `D` were
exhausted, so it is minimal. Before each `D` iteration, append a
**copy** of `V` to a trace list. To backtrack from `(N, M)`, walk the
snapshots in reverse: the snapshot tells you whether `V[k-1]` or
`V[k+1]` won at that `D`, hence whether the last edit was a delete
or an insert; first unwind the snake keeps (in reverse), then emit
that single edit, and continue from the predecessor point.

For `unified_diff`, group change ops: two neighbouring changes go
in one hunk iff the keep-gap between them is `<= 2 * context`. A hunk
is its changes padded by `context` keeps on each side, clipped to
the script bounds.

## Level 3 — Hunk Headers, the Zero-Length Rule, and Pitfalls

- Range text: omit `,len` **iff** `len == 1` (keep `,0`). Start is
  `first_index + 1` normally, but for a 0-length range it is
  `first_index` — the line *before* the insertion point. Inserting
  into an empty file is therefore `@@ -0,0 +1 @@`.
- Count a hunk's a-side length as keeps + deletes inside it, b-side
  as keeps + inserts; starts come from counting consumed items
  before the hunk, not from op indices.
- Print each maximal non-keep block as all deletions, then all
  insertions — Myers may hand you them interleaved, Git does not.
- Backtracking pitfall: compare using the snapshot taken *before*
  iteration `D`, never the live `V` (already overwritten by later
  diagonals). Off-by-one in the `V` array offset (`k` ranges over
  negatives) is the other classic bug — size it `2*(N+M)+1` and
  index with a fixed offset.
- `apply_diff` is your oracle while developing: every script you
  generate must replay `a` into exactly `b`, with keeps matching a
  brute-force LCS length on small random inputs.
