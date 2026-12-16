# Lesson 05-05: Volcano Query Execution Engine

**Track:** `05-storage-systems` | **Difficulty:** L3 (Systems Engineer) | **Language:** Go | **Est. Time:** 90 min

---

## 1. Why This Matters

PostgreSQL, SQLite, MySQL, and Spark all execute relational query plans by composing small operators into a tree. In 1994, Goetz Graefe introduced the **Volcano (Iterator) Model**: every operator—whether a table scan, filter, hash join, or aggregation—implements the exact same 3-method interface: `Open()`, `Next()`, and `Close()`.

Pulling one row at a time from the root operator streams data cleanly through deep pipelines, and separating the **logical plan** (`PlanNode`) from the **physical operators** lets a rule-based **optimizer** push filters down before expensive joins!

---

## 2. Core Mental Model

```text
                TopK(ORDER BY total DESC LIMIT 3)
                             │  Next()
                Aggregate(GROUP BY dept, SUM(amount))
                             │  Next()
                HashJoin(orders.user_id = users.id)
                  /                         \
    Filter(country == "IN")           SeqScan(orders)
          │
    SeqScan(users)
```

### Pull-Based Execution (`Operator`)
- `Open() error`: initializes state (or builds the hash table on the left child for `HashJoin`, or sorts inputs for `SortMergeJoin`).
- `Next() (Row, bool, error)`: returns `(row, true, nil)` or `(nil, false, nil)` on EOF.
- `Close() error`: releases child resources cleanly.

### Logical Plan & Predicate Pushdown (`Optimize`)
- **Push Filter below Project:** If a `Filter` sits above a `Project` and all columns needed by the filter are available, push `Filter` below `Project` so fewer rows get projected.
- **Push Filter into Join:** If a `Filter` sits above a `Join(left, right)` and its `RequiredCols` belong strictly to `left` (in `left` and **not** in `right`, respecting right-wins column merging), push the `Filter` onto `left`; if its `RequiredCols` belong to `right`, push it onto `right`.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 05-05
```

Open `work/05-05/volcano.go` and implement:
1. Operators implementing `Operator`:
   - `NewSeqScan(rows []Row, hooks ...func(Row))` (invokes optional `hooks` on each yielded row)
   - `NewFilter(child Operator, pred func(Row) bool)`
   - `NewProject(child Operator, cols []string)`
   - `NewHashJoin(left, right Operator, leftKey, rightKey string)`
   - `NewSortMergeJoin(left, right Operator, leftKey, rightKey string)` (supports duplicate keys!)
   - `NewAggregate(child Operator, groupBy []string, aggs []AggSpec)` (`AggCount` -> `int`, `AggSum`/`AggAvg` -> `float64`, `AggMin`/`AggMax` -> typed value or `nil`)
   - `NewTopK(child Operator, orderBy string, desc bool, k int)`
2. `Optimize(plan *PlanNode) *PlanNode` — push `PlanFilter` nodes down past `PlanProject` and onto matching sides of `PlanJoin` using `RequiredCols`.
3. `Compile(plan *PlanNode) (Operator, error)` & `Execute(op Operator) ([]Row, error)`.

Run the automated test suite:
```bash
./learn test 05-05
```

---

## 4. Further Reading
- Goetz Graefe, *Volcano — An Extensible and Parallel Query Evaluation System* (IEEE TKDE, 1994)
- Hellerstein, Stonebraker, Hamilton, *Architecture of a Database System* (2007)
