# Hints for 05-05: Volcano Query Execution Engine

## Level 1 — Row Cloning & Join Key Merging
Always copy rows (`maps.Clone(row)`) before modifying or merging them so operators never mutate slices/maps owned by upstream inputs. When merging `leftRow` and `rightRow` in a join, copy `leftRow` first and then copy `rightRow` keys (or allow overlapping join keys cleanly).

## Level 2 — `SortMergeJoin` with Duplicate Keys
Do not assume join keys are unique! When both `left` and `right` have multiple rows with the same key `k` (e.g., 2 left rows × 3 right rows = 6 pairs):
1. Sort both materialized inputs by their join key (converting keys to comparable strings or `cmp` helper).
2. Advance pointers `i`, `j` until `key(left[i]) == key(right[j])`.
3. Find the matching run bounds `[i..iEnd)` on the left and `[j..jEnd)` on the right, and emit the Cartesian product of those two runs before setting `i = iEnd, j = jEnd`!

## Level 3 — Predicate Pushdown in `Optimize`
Write a helper `availableCols(n *PlanNode) map[string]bool` (or track schemas via `Scan` columns / inferred output columns; if a `Scan` provides `Cols` or `Rows`, you know every column belonging to `left` vs. `right`!).
- First recursively optimize `n.Left` and `n.Right`.
- If `n.Kind == PlanFilter`:
  - If `n.Left.Kind == PlanProject`: push `n` below `PlanProject` (provided `n.RequiredCols` doesn't reference anything absent from `n.Left`).
  - If `n.Left.Kind == PlanJoin`: check if `n.RequiredCols` is a subset of `leftCols` (push onto `join.Left`) or `rightCols` (push onto `join.Right`), and re-optimize!
