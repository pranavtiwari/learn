# Lesson 05-07: SQL Mastery, Composite Indexes & Query Plan Optimization

**Track:** `05-storage-systems` | **Difficulty:** L2 (Builder) | **Language:** Go | **Est. Time:** 75 min

> Prerequisite: 05-04 builds the disk-backed B+Tree index assumed here ("an index is a sorted B-Tree over key columns"). This lesson is self-contained — you never touch pages, only the planner logic that decides *whether* using one pays off.

---

## 1. Why This Matters

A SQL query planner answers one question for every query: **scan the entire table, or dive into an index?** Getting that decision wrong causes the most common production database outages. A missing or mis-ordered composite index turns a 1 ms lookup into a full sequential scan over a hundred-million-row table, whereas forcing an index on a low-selectivity column (`active = true`) triggers thousands of random heap fetches that run *slower* than reading the table sequentially.

Three ideas govern how real planners (PostgreSQL, MySQL, SQLite) pick an access path: **leftmost-prefix index ordering**, **selectivity estimation** from table statistics (`RowCount` and per-column distinct counts `NDV`), and a **cost model** comparing sequential I/O against B+Tree descent plus heap fetches. Knowing when an index covers a query outright—avoiding the heap altogether—completes the physical picture.

Query performance also breaks one layer higher in application code through **deep `OFFSET` pagination** and **N+1 query loops**. Implementing the planner, executor, keyset paginator, and query-shape repeat detector from first principles equips you to diagnose both `EXPLAIN` plan regressions and ORM query pathologies.

> **Scope note:** the plan's deliverable mentions an SQLite-backed benchmark. This curriculum's zero-external-dependency rule forbids third-party drivers and requires hermetic stdlib-only tests, so SQLite is out of scope — you build the in-memory planner/executor such an engine would use, which is where the learning is.

---

## 2. Core Mental Model

### Composite Indexes: Leftmost Prefix & Covering Scans

A composite B+Tree index `(a, b, c)` sorts entries lexicographically—first by `a`, then by `b` within each `a`, then by `c` within each `(a, b)`:

```text
Index (a, b, c) — sorted lexicographically by (a, then b, then c)

  a=5 ─┬─ b=1 ─┬─ c=2
       │       └─ c=9
       └─ b=7 ─┬─ c=3
               └─ c=8
  a=6 ─┬─ ...
```

Because keys are grouped hierarchically, an index can only seek predicates that form a **usable leftmost prefix**: leading columns matched with `=`, optionally followed by **at most one** column matched with a range (`<, <=, >, >=`), after which the seekable prefix stops:

| Predicates | Usable Prefix on `(a, b, c)` | Why |
|---|---|---|
| `a = 5 AND b = 1` | `[a, b]` | Two leading equalities narrow to one contiguous range |
| `a = 5 AND b > 1 AND c = 9` | `[a, b]` | Range on `b` ends prefix; `c` values scatter across `b > 1` |
| `a >= 1 AND b = 2` | `[a]` | Range on `a` immediately stops prefix |
| `b = 1` | `[]` | Unusable: `b = 1` is interleaved under every `a` |

An index plan is **covering** (`Covering = true`) when every column in `selectedColumns` **and** every column referenced in `preds` belongs to `idx.Columns`—letting the engine answer the query from the index alone without fetching heap rows.

### Selectivity Estimation & Cost Model

Under an independence assumption, `EstimateSelectivity(stats, preds)` multiplies per-predicate factors and clamps the product to `(0, 1]`:

- `=`: `1 / max(1, stats.NDV[col])` (missing or non-positive `NDV` defaults to `0.1`).
- `<`, `<=`, `>`, `>=`: `0.25`.
- `<>`: `0.9`.
- Unknown operators: `1.0` (the planner never crashes on bad operators).

`ChoosePlan` uses `rowCount = stats.RowCount` (falling back to `len(table.Rows)` if `<= 0`) to compare sequential vs. index access:

```text
estimatedRows = rowCount * EstimateSelectivity(stats, preds)
seqCost       = rowCount
indexCost     = 2 * log2(rowCount + 1) + estimatedRows   // B-Tree descent + heap fetches
```

**Worked contrast (`rowCount = 10,000`):**
- Predicate `a = 1` with `NDV["a"] = 10,000`: `estimatedRows = 1`, `indexCost = 2*log2(10001) + 1 ≈ 27.58 < 10,000` → **index wins**.
- Predicate `a = 1` with `NDV["a"] = 1` (constant column): `estimatedRows = 10,000`, `indexCost ≈ 10,026.58 >= 10,000` → **sequential scan wins** because index traversal adds pure overhead when every row matches.

An index is chosen **only** when `len(usable) > 0` and `indexCost < seqCost` (strictly cheaper), breaking ties by longest `UsableColumns` and then slice order.

### Keyset Pagination & N+1 Query Detection

- **Keyset vs. `OFFSET` pagination:** `OFFSET 100000` must scan and discard 100,000 rows per page, and new inserts before the window shift offsets and cause duplicate or skipped rows. `KeysetPage(sortedRows, keyColIdx, afterCursor, limit)` filters `key > afterCursor` directly, returning up to `limit` rows, `NextCursor` (last returned key), and `HasMore`.
- **N+1 detection:** Issuing `SELECT ... WHERE id = ?` inside an application loop turns one round-trip into $N$ network RTTs. `NormalizeShape(sql)` replaces single-quoted strings (`'[^']*'`) and numeric literals (`[0-9]+(?:\.[0-9]+)?`) with `?`, grouping structurally identical queries so `DetectRepeats(records, minCount)` surfaces noisy loops.

### Failure Modes & Edge Cases

- **Planner resilience vs. execution strictness:** `ChoosePlan` and `EstimateSelectivity` never return errors on unknown columns or operators (falling back to `"seq"` / factor `1`). In contrast, `CompareValues`, `Match`, and `Execute` strictly error on unknown operators (e.g., `!=` instead of `<>`), unknown columns, short rows, or mismatched types (such as `int64` vs. `string`).
- **Cross-type numeric comparison:** `CompareValues` compares two integers as `int64`, promotes to `float64` if either side is `float32`/`float64`, compares strings lexicographically, and orders bools `false < true`.
- **Pagination edges:** When `limit <= 0` or `afterCursor` is past the final row, `KeysetPage` returns empty `Rows` (`[][]any{}`), `NextCursor = nil`, and sets `HasMore = (filtered > 0)`.
- **Repeat detection sorting:** `DetectRepeats` treats `minCount <= 0` as `1`, uses explicit `QueryRecord.Shape` when non-empty (falling back to `NormalizeShape(SQL)`), skips empty shapes, and sorts by `Count` descending then `Shape` ascending.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 05-07
```

Open `work/05-07/sqlplan.go` and implement:

1. **Table & value comparison** — `(t *Table) ColumnIndex(name string) (int, bool)`, `CompareValues(a, b any) (int, error)`, and `Match(pred Predicate, rowVal any) (bool, error)` supporting `=`, `<`, `<=`, `>`, `>=`, `<>`.
2. **Selectivity & cost-based planner** — `EstimateSelectivity(stats Stats, preds []Predicate) float64` and `ChoosePlan(table *Table, indexes []Index, preds []Predicate, stats Stats, selectedColumns []string) Plan`.
3. **Executor** — `Execute(table *Table, preds []Predicate) ([][]any, error)` returning all rows matching every predicate in original table order.
4. **Keyset pagination** — `KeysetPage(sortedRows [][]any, keyColIdx int, afterCursor any, limit int) Page`.
5. **N+1 shape detector** — `NormalizeShape(sql string) string` and `DetectRepeats(records []QueryRecord, minCount int) []RepeatedQuery`.

Run the automated test suite:
```bash
./learn test 05-07
```

---

## 4. Further Reading
- Markus Winand, *Use The Index, Luke* — the definitive guide to composite-index rules, leftmost prefix, and keyset pagination (usetheindex.luke)
- Martin Kleppmann, *Designing Data-Intensive Applications*, Chapter 3 — B-Trees, indexes, and query execution context
- PostgreSQL Documentation: *Indexes* and *Planner Statistics* (NDV and histograms) — postgresql.org/docs
- Network RTTs and why `N+1` loops destroy tail latency — [guides/latency-numbers.md](../../../guides/latency-numbers.md)
- Lesson `05-04`: [Disk-Backed B+Tree Index](../04-disk-backed-bplustree/README.md)
