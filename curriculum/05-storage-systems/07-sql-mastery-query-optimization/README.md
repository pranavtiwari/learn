# Lesson 05-07: SQL Mastery, Composite Indexes & Query Plan Optimization

**Track:** `05-storage-systems` | **Difficulty:** L2 (Builder) | **Language:** Go | **Est. Time:** 75 min

> Prerequisite: 05-04 builds the disk-backed B+Tree index assumed here ("an index is a sorted B-Tree over key columns"). This lesson is self-contained — you never touch pages, only the planner logic that decides *whether* using one pays off.

---

## 1. Why This Matters

A query planner answers one question for every query: **scan everything, or dive into an index?** Getting it wrong is the classic production incident — a missing or mis-ordered index turns a 1 ms lookup into a full sequential scan over a hundred-million-row table, while a needlessly-indexed low-selectivity predicate does random heap fetches that are *slower* than scanning.

Three ideas drive almost every real plan choice (PostgreSQL, MySQL, SQLite all implement some version):

- **Leftmost prefix:** a composite index `(a, b, c)` is sorted first by `a`, then by `b` within each `a`, then `c` within each `(a,b)`. It can only seek predicates that constrain a prefix — a predicate on `b` alone cannot seek, because all `a` values are interleaved.
- **Equality before range:** `a = ? AND b > ?` seeks a contiguous index range. Once a range column appears, later columns are only filterable, not seekable — their values vary freely inside the range.
- **Selectivity:** how much of the table a predicate matches. Equality on a near-unique column matches ~1 row (index wins); equality on a boolean matches half the table (scan wins). Real planners estimate this from **histograms** and per-column distinct counts; here `Stats.NDV` (number of distinct values) is the zero-order histogram.

> **Scope note:** the plan's deliverable mentions an SQLite-backed benchmark. This curriculum's zero-external-dependency rule forbids third-party drivers and requires hermetic stdlib-only tests, so SQLite is out of scope — you build the in-memory planner/executor such an engine would use, which is where the learning is.

---

## 2. Core Mental Model

```text
Index (a, b, c) — sorted lexicographically by (a, then b, then c)

  a=5 ─┬─ b=1 ─┬─ c=2        seekable:   a = 5
       │       └─ c=9                     a = 5 AND b = 1
       └─ b=7 ─┬─ c=3                     a = 5 AND b > 1   (range ends prefix)
               └─ c=8
  a=6 ─┬─ ...

  predicate on b alone ....... NOT seekable (a interleaves all b values)
  predicate on c alone ....... NOT seekable
  a > 5 AND b = 1 ............ seekable prefix is just [a]; b is filtered
```

**Covering indexes:** when every column a query reads (selected + predicate columns) is in the index, the planner answers from the index alone and never visits the heap — "index-only scan." Wider indexes cover more queries but cost more write/storage overhead.

**Cost model (the exact one you implement):**

```text
rowCount      = stats.RowCount (fallback: len(table.Rows))
estimatedRows = rowCount * EstimateSelectivity(preds)
seq cost      = rowCount
index cost    = 2*log2(rowCount+1) + estimatedRows
```

Pick the usable index with the lowest cost, but only if it beats the sequential scan. `EstimateSelectivity` multiplies per-predicate factors under an independence assumption: `=` → `1/max(1, NDV[col])` (missing NDV → `0.1`), range (`<, <=, >, >=`) → `0.25`, `<>` → `0.9`, clamped to `(0, 1]`.

**Two application-level pathologies you also implement detectors for:**

- **N+1 queries:** a loop issues one `SELECT ... WHERE id = ?` per row instead of one `IN (...)` query. Detect it by normalizing literals away (`42`/`'bob'` → `?`) to get a *shape* and counting repeats.
- **Keyset vs OFFSET pagination:** `OFFSET 100000` must step over (and discard) 100k rows every page, and rows inserted mid-pagination shift every window — duplicates/gaps. Keyset pagination (`WHERE id > ?cursor ORDER BY id LIMIT n`, cursor = last key returned) seeks directly and is stable under inserts before the cursor.

Edge cases: unknown columns/operators and incomparable value types are errors in execution/matching; the planner never errors — it just falls back to a sequential scan. Numeric comparisons cross `int64`/`float64` (compare as float if either side is float, as int if both are ints).

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 05-07
```

Open `work/05-07/sqlplan.go` and implement:

1. **Values & matching** — `Table.ColumnIndex`, `CompareValues(a, b)` (numeric/string/bool, mixed int64/float64), and `Match(pred, rowVal)` for ops `=, <, <=, >, >=, <>`.
2. **Selectivity** — `EstimateSelectivity(stats, preds)` per the factors above.
3. **Planner** — `ChoosePlan(table, indexes, preds, stats, selectedColumns)`: usable prefix = leading `=` columns plus optionally one range column; cost model above; `Covering` when selected + predicate columns ⊆ index columns.
4. **Executor** — `Execute(table, preds)` returning rows matching *all* predicates in original order.
5. **Keyset pagination** — `KeysetPage(sortedRows, keyColIdx, afterCursor, limit)`: rows with key `> afterCursor` (nil = start), `NextCursor`, `HasMore`.
6. **N+1 detection** — `NormalizeShape(sql)` (literals → `?`) and `DetectRepeats(records, minCount)` sorted by count desc, then shape asc.

Run the automated test suite:
```bash
./learn test 05-07
```

---

## 4. Further Reading

- Markus Winand, *Use The Index, Luke* — the definitive guide to composite-index rules and the leftmost-prefix principle (usetheindex.luke)
- Kleppmann, *Designing Data-Intensive Applications*, Ch. 3 — indexes, B-Trees, query planning context
- PostgreSQL docs: "Indexes" and "Planner Statistics" (NDV/histograms) — postgresql.org/docs
