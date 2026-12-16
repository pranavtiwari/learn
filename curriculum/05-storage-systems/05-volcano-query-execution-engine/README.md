# Lesson 05-05: Volcano Query Execution Engine

**Track:** `05-storage-systems` | **Difficulty:** L3 (Systems Engineer) | **Language:** Go | **Est. Time:** 90 min

---

## 1. Why This Matters

PostgreSQL, SQLite, MySQL, and Spark all execute relational queries by composing small physical operators into an execution tree. In 1994, Goetz Graefe introduced the **Volcano (Iterator) Model**: every operator—whether a sequential scan, predicate filter, projection, join, or aggregation—implements the same three-method pull interface: `Open()`, `Next()`, and `Close()`.

That uniform interface is why query engines are modular. An operator never needs to know what sits below it: `HashJoin` simply calls `left.Next()` and `right.Next()`, while `TopK` pulls from `Aggregate` or `Filter` identically. Pulling one tuple at a time lets streaming operators pass rows through deep pipelines with $O(1)$ per-tuple memory and allows parent operators to stop early without materializing the entire result set.

Separating the **logical query plan** (`PlanNode`) from **physical operators** (`Operator`) unlocks the second pillar of a query engine: **rule-based optimization**. Before compiling a plan into iterators, an optimizer can rewrite the tree—pushing `Filter` nodes below projections and into join inputs—to shrink intermediate cardinalities while preserving exact query semantics.

---

## 2. Core Mental Model

### Pull-Based Iterator Lifecycle & Operator Taxonomy

```text
                TopK(ORDER BY total DESC LIMIT 1)       [pipeline-breaker: sorts in Open()]
                             │  Next()
                Aggregate(GROUP BY dept, SUM(amount))   [pipeline-breaker: hashes groups in Open()]
                             │  Next()
                HashJoin(orders.uid = users.user_id)    [builds hash table on left in Open(); streams right]
                   /                         \
    Filter(country == "IN")           SeqScan(orders)   [streaming: O(1) memory per Next()]
          │
    SeqScan(users)
```

- **`Open() error`:** Initializes operator state and opens children. Streaming operators (`SeqScan`, `Filter`, `Project`) just reset cursors or open their single child; `HashJoin` drains and indexes `left`, closes `left`, and opens `right`; blocking operators (`SortMergeJoin`, `Aggregate`, `TopK`) drain their inputs and compute intermediate results during `Open()`.
- **`Next() (Row, bool, error)`:** Returns `(row, true, nil)` for the next tuple, or `(nil, false, nil)` on EOF.
- **`Close() error`:** Releases child resources cleanly (`Execute` must always close `op` via `defer`).

### Join, Grouping & Ordering Semantics

Implementing relational operators in dynamically typed `Row` (`map[string]any`) maps highlights subtle invariants that production engines must get right:

- **Right-wins row merging (`mergeRows`):** When joining `left` and `right` rows, all `left` columns are copied first and `right` columns overwrite on collision.
- **Type-aware key normalization (`keyString` / `compareValues`):** Go `map[any]` keys treat `int(5)` and `float64(5.0)` as distinct keys! Both `HashJoin`, `SortMergeJoin`, `Aggregate`, and `TopK` must rank types consistently (`nil < bool < numeric < string < other`) and convert all numeric types to `float64` (normalizing `-0.0` to `+0.0`) when hashing or comparing.
- **SQL `NULL` (`nil`) join semantics:** In SQL inner equi-joins, `nil` never equals `nil`. Both `HashJoin` and `SortMergeJoin` must skip rows whose join key is `nil` (or missing), and must never confuse `nil` with the string `"<nil>"`!
- **Duplicate keys in `SortMergeJoin`:** Sort both drained inputs stably, advance through runs of equal keys (`[i..iEnd)` on left, `[j..jEnd)` on right), and emit the full Cartesian product `len(leftRun) × len(rightRun)` before advancing `i = iEnd, j = jEnd`.
- **Collision-free `Aggregate` keys & types:** Joining group columns with `"|"` breaks if `("a|b", "c")` collides with `("a", "b|c")`. Length-prefix each canonicalized column (`len:part;`) instead. Output types are strict: `AggCount` (`"*"` or `""` counts all rows; named col counts non-nil values) → `int`; `AggSum`/`AggAvg` → `float64` (`AggAvg` divides by numeric value count, defaulting to `0.0`); `AggMin`/`AggMax` → typed value or `nil`.

### Worked Logical Optimization Trace: Predicate Pushdown

Consider filtering `tier == "pro"` *after* projecting and joining `users` with `orders`:

```text
Before Optimize:                               After Optimize:
  Filter(tier == "pro")                          Project(id, tier, oid, amt)
        │                                              │
  Project(id, tier, oid, amt)                    Join(id = uid)
        │                                          /          \
  Join(id = uid)                         Filter(tier=="pro")   Scan(orders)
    /          \                                │
Scan(users)   Scan(orders)                 Scan(users)
```

`Optimize(plan)` clones and recursively optimizes children bottom-up, then applies two pushdown rules when `n.Kind == PlanFilter`:
1. **Past `PlanProject`:** If `n.RequiredCols` is non-empty and a subset of `planCols(proj.Left)`, rewrite `Filter(Project(X))` to `Project(Optimize(Filter(X)))`.
2. **Into `PlanJoin`:** Because `mergeRows` is **right-wins**, a filter on a column present on *both* sides reads the `right` value after the join. Therefore:
   - Push onto `join.Left` **only** if `RequiredCols ⊆ leftCols` **AND** `RequiredCols` is **disjoint** from `rightCols`.
   - Push onto `join.Right` if `RequiredCols ⊆ rightCols`.

### Failure Modes & Edge Cases

- **Shared-column pushdown bug:** Pushing a filter on `status` into `Join.Left` when both `Left` and `Right` have a `status` column silently changes query results because post-join `status` comes from `Right`.
- **`SeqScan` row aliasing & hooks:** Clone each row (`maps.Clone`) before invoking optional `hooks` and yielding it so downstream mutations never corrupt the backing slice.
- **`TopK` boundary:** `k <= 0` must yield 0 rows (`nil` / empty slice), never slice out of bounds or return all rows.
- **`Compile` errors:** Return an error on `nil` plans or unknown `PlanKind` values.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 05-05
```

Open `work/05-05/volcano.go` and implement:

1. **Volcano Operators** (`Open`, `Next`, `Close`):
   - `NewSeqScan(rows []Row, hooks ...func(Row))` — yield cloned rows in order, invoking non-nil `hooks`.
   - `NewFilter(child Operator, pred func(Row) bool)` — stream rows satisfying `pred`.
   - `NewProject(child Operator, cols []string)` — yield rows containing only `cols`.
   - `NewHashJoin(left, right Operator, leftKey, rightKey string)` — build hash table on `left` in `Open()`, probe with `right`, skip `nil` keys, merge right-wins.
   - `NewSortMergeJoin(left, right Operator, leftKey, rightKey string)` — sort both sides stably, handle duplicate-key Cartesian runs, skip `nil` keys.
   - `NewAggregate(child Operator, groupBy []string, aggs []AggSpec)` — length-prefixed group keys, `AggCount`/`AggSum`/`AggAvg`/`AggMin`/`AggMax`.
   - `NewTopK(child Operator, orderBy string, desc bool, k int)` — stable sort by `orderBy`, return up to `k` rows (`0` if `k <= 0`).
2. **`Optimize(plan *PlanNode) *PlanNode`** — clone and push `PlanFilter` below `PlanProject` and into safe `PlanJoin` branches using `RequiredCols`.
3. **`Compile(plan *PlanNode) (Operator, error)` & `Execute(op Operator) ([]Row, error)`** — lower `PlanNode` trees (`PlanScan`, `PlanFilter`, `PlanProject`, `PlanJoin` → `NewHashJoin`) and drain/close any `Operator`.

Run the automated test suite:
```bash
./learn test 05-05
```

---

## 4. Further Reading
- Goetz Graefe, *Volcano — An Extensible and Parallel Query Evaluation System* (IEEE TKDE, 1994)
- Hellerstein, Stonebraker, Hamilton, *Architecture of a Database System* (2007)
- Melnik et al., *Dremel: Interactive Analysis of Web-Scale Datasets* — [papers/dremel.md](../../../papers/dremel.md)
