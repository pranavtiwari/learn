# Hints for 11-04: Vectorized Analytical Execution

## Level 1 — Batches and Selection Vectors

A batch is three parallel slices (`Category`, `Value`, `Valid`); row *i* is the triple at index *i*. Filters never copy rows — they return a `Selection` (`[]int32` of row indices, ascending). Downstream operators iterate only the selected indices, which is where the speedup over tuple-at-a-time comes from.

## Level 2 — Filters, Nulls, Hash Aggregation

`FilterCategory`/`FilterValueGT` are single tight loops appending indices where `Valid[i]` holds and the predicate matches (strict `>` for the value filter; reject NaN thresholds). `FilterAnd` is a merge-intersection of two sorted selections. `GroupByCategory` hashes selected valid rows into `map[string]*agg` tracking count/sum/min/max, then emits results sorted by category with `Mean=Sum/Count`. A nil selection means "all rows"; an explicitly empty selection means "no rows".

## Level 3 — Pitfalls

Nulls must be excluded twice over: filters skip invalid rows, and aggregation/sum skip invalid rows even if a caller hand-builds a selection containing them. Validate every selection index (negative or `>= NumRows` is `ErrInvalidInput`, not a panic) and validate ragged/nil batches up front. `Materialize` must deep-copy slices. Keep `RowAtATimeGroupBy` semantically identical — the tests diff the two implementations on seeded random batches.
