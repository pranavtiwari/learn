# Hints for 11-01: Columnar File Format (Mini Parquet)

## Level 1 — Column Chunk Layout

Think column-at-a-time, not row-at-a-time. Each chunk is: null bitmap (1 bit/row) + dictionary of distinct non-null values + RLE runs of dictionary codes. The footer (JSON is fine) holds schema, row-group offsets, and per-column min/max/null-count so `Scan` can projection-prune and skip row groups before decoding anything.

## Level 2 — Encoding, Stats, and Skip Rules

Build the dictionary in first-seen order; encode nulls with a sentinel code `len(dict)` so RLE runs cover nulls too. Stats: min/max over non-nulls only, `HasMinMax=false` when all-null. Skip rules: `eq` skips outside `[min,max]`; `lt` skips when `min >= pred`; `gt` skips when `max <= pred`; `lte` when `min > pred`; `gte` when `max < pred`; `ne` only when `min==max==pred`. All-null group: always skip for any predicate. Frame each row group with length+CRC32 and validate on `Open`.

## Level 3 — Pitfalls

Values are distinguishable only by which field is non-zero, so validate type mismatches by checking the *other* fields are zero. On decode, cross-check the bitmap against decoded nulls and reject out-of-range dictionary codes. Watch the empty-table case: still emit exactly one (empty) row group. Keep row-group size `<=0` and ragged columns as `ErrInvalidInput`, not panics.
