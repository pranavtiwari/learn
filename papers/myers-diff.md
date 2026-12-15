# Paper Distillation: *An $O(ND)$ Difference Algorithm and Its Variations*

**Author:** Eugene W. Myers (*Algorithmica*, 1986) | **Difficulty:** L2 (Builder)  
**Paired Lessons:** `01-05` (Dynamic Programming & Myers Diff), [`02-01`](../curriculum/02-version-control/01-git-internals/README.md)

---

## 1. The Core Problem

Given two files of lengths $N$ and $M$ lines, how do you compute the **smallest diff** (Shortest Edit Script, SES / Longest Common Subsequence) fast enough for developer tools like `git diff`?

Standard dynamic programming builds an entire $N \times M$ table—taking $O(NM)$ time and memory. For two 50,000-line files that differ by only 10 lines, allocating 2.5 billion cells is absurdly wasteful.

---

## 2. Key Mechanisms & Trade-offs

- **The Edit Graph:**
  - Model diffing as finding the shortest path from $(0, 0)$ to $(N, M)$ on a grid:
    - **Right step** $(+1, 0)$: delete line from `A` (cost `1`)
    - **Down step** $(0, +1)$: insert line from `B` (cost `1`)
    - **Diagonal step** $(+1, +1)$: free match when `A[x] == B[y]` (**"snake"**, cost `0`!)
- **Greedy BFS Over Edit Distance $D$:**
  - Let $D$ be the number of edits (`insert + delete`). Instead of filling the whole grid, Myers runs a breadth-first search by increasing $D = 0, 1, 2, \dots$ along diagonals $k = x - y$.
  - On each diagonal $k$, track only the **farthest-reaching $x$** (`V[k]`) achievable in $D$ edits, greedily sliding down every matching diagonal snake for free.
  - **Complexity:** $O((N + M) D)$ worst-case, and near-instant $O(N + D^2)$ when files are similar ($D \ll N$)!
- **Linear-Space Refinement:** By searching simultaneously from both $(0,0)$ and $(N,M)$ (Hirschberg's divide-and-conquer trick), space drops from $O(D^2)$ to $O(N + M)$.

---

## 3. Production Failure Modes & Subtle Gotchas

- **Human-Unreadable Valid Diffs:** Multiple shortest edit scripts have the same minimal cost $D$. Naive Myers can split across blank lines or braces awkwardly—which is why `git diff --patience` / `--histogram` prefer matching unique anchor lines first.
- **Huge Generated Files:** If two huge files are completely unrelated ($D \approx N + M$), Myers degrades back to $O(N^2)$—production diff tools cap effort or bail out on binary/minified blobs.

---

## 4. Engineer's Takeaway
> When real-world inputs are mostly similar ($D \ll N$), parameterize your algorithm by the **size of the difference ($D$)** rather than the size of the input ($N$).
