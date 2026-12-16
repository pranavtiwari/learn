# Lesson 11-04: Vectorized Analytical Execution & Columnar Aggregations

**Track:** `11-data-streaming` | **Difficulty:** L3 (Systems Engineer) | **Language:** Go | **Est. Time:** 90 min
**Prerequisite:** 11-01, 05-05

> Reference: "Vectorized Query Execution" (Balkesen et al., DaMoN 2013); Velox/Arrow compute kernels.

---

## 1. Why This Matters

The Volcano iterator model (05-05) materializes one tuple at a time through virtual-call chains: poor instruction cache use, no tight loops, heavy interface boxing. Vectorized engines instead process fixed-size columnar batches (typically 1,024 rows): a filter is one tight loop over a typed slice producing a *selection vector* of row indices, and aggregation iterates only selected rows — no row copying, no per-tuple dispatch. DuckDB, Velox, and Arrow compute all use this shape. This lesson makes the speedup measurable against a row-at-a-time reference with identical results.

---

## 2. Core Mental Model

```text
RecordBatch:  Category []string | Value []float64 | Valid []bool   (parallel columns)
FilterCategory(b,"a")  ─► Selection [0 2]      (valid rows only; index 3 invalid)
FilterValueGT(b,2)     ─► Selection [2 4 5]
FilterAnd(s1,s2)       ─► Selection [2]        (merge-intersection, both sorted)
GroupByCategory(b,sel) ─► [{Category,Count,Sum,Min,Max,Mean}] sorted by category
nil Selection = all rows.  Rows with Valid=false are always skipped (null semantics).
```

Invariants and edge cases:

- **Selection vectors** are sorted ascending `[]int32` row indices; `FilterAnd` merge-intersects them in linear time.
- **Nulls:** a row with `Valid[i]==false` never passes a filter and is skipped by aggregation/sum even if explicitly selected.
- **GroupBy** is a hash aggregation (`map[string]*agg`) emitted sorted by category; `Count` counts only valid rows; `Mean = Sum/Count`.
- **Validation:** ragged columns, nil batches, out-of-range selection indices, and NaN thresholds are `ErrInvalidInput` (never panics).
- **Materialize** copies selected rows into a fresh batch (mutating it must not affect the source).
- `RowAtATimeGroupBy` is the correctness reference: identical output to `GroupByCategory(b, nil)`.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 11-04
```

Open `work/11-04/vectorized.go` (package `vectorized`) and implement:

```go
type RecordBatch struct { Category []string; Value []float64; Valid []bool }
func NewRecordBatch(category []string, value []float64, valid []bool) (*RecordBatch, error)
func (b *RecordBatch) NumRows() int
type Selection []int32
func (s Selection) Len() int
type GroupResult struct { Category string; Count int; Sum, Min, Max, Mean float64 }

func FilterCategory(b *RecordBatch, cat string) (Selection, error)
func FilterValueGT(b *RecordBatch, threshold float64) (Selection, error)
func FilterAnd(a, b Selection) Selection
func GroupByCategory(b *RecordBatch, sel Selection) ([]GroupResult, error) // nil sel = all rows
func SumValues(b *RecordBatch, sel Selection) (float64, error)
func Materialize(b *RecordBatch, sel Selection) (*RecordBatch, error)
func ProcessBatches(batches []*RecordBatch, cat string, threshold float64) ([]GroupResult, error) // filter cat AND value>threshold, combine across batches
func RowAtATimeGroupBy(b *RecordBatch) ([]GroupResult, error) // reference implementation
```

Run the automated test suite (benchmarks compare vectorized vs row-at-a-time):

```bash
./learn test 11-04
./learn bench 11-04 --solution
```

---

## 4. Further Reading

- Balkesen et al., "Vectorized Query Execution" (DaMoN 2013).
- DuckDB paper — columnar/vectorized execution and selection vectors.
- Apache Arrow columnar format & compute kernels documentation.
