# Hints for 05-07: SQL Mastery, Composite Indexes & Query Plan Optimization

## Level 1 — Mental Model: Prefixes, Ranges, and Costs

Think of a composite index as a sorted phone book ordered by (a, then b, then
c). You can only jump straight to a section when you know the leading entries:
a predicate on `b` alone can't seek, because every `b` value repeats under each
`a`. Equality predicates "pin" the scan to one section; a range predicate
(`b > 5`) pins it to a *span*, and anything after a range is just filtered
while scanning that span — never seekable.

The planner question is then arithmetic: scanning everything costs `rowCount`;
seeking costs a B-Tree descent (`2*log2(rowCount+1)`) plus one heap fetch per
estimated matching row. An index only wins when the predicate is selective
enough that `estimatedRows` is much smaller than `rowCount`.

## Level 2 — Algorithm & Edge-Case Guidance

### Selectivity (`EstimateSelectivity`)
- Start with factor `1.0` and multiply per predicate: `=` divides by
  `max(1, NDV[col])` (missing/non-positive NDV → factor `0.1`), range ops
  (`<, <=, >, >=`) multiply by `0.25`, `<>` by `0.9`.
- Clamp the final product into `(0, 1]`. Empty predicate list → `1.0`.

### Usable prefix (`ChoosePlan`)
- Precompute two sets from the predicates: columns with `=`, columns with a
  range op. Walk `index.Columns` in order: append the column if it has `=`;
  else if it has a range op, append it and **stop**; else stop immediately.
- Empty prefix → index unusable. Compute `estimatedRows` once from *all*
  predicates; every usable index shares `indexCost = 2*log2(n+1) + estRows`,
  so it beats the seq scan only when `indexCost < rowCount`.
- `Covering`: every selected column *and* every predicate column must be in
  the index's column set — and the plan must be an index plan.

### Matching, execution, pagination, shapes
- `CompareValues`/`Match`: both ints → compare as int64; either float →
  compare as float64; both strings → lexicographic; anything else/mixed →
  error. Validate the operator before comparing.
- `Execute`: resolve all predicate columns first (unknown column is an error
  even if the table is empty), then filter rows in original order, propagating
  `Match` errors.
- `KeysetPage`: assume rows sorted ascending by a unique key; keep rows with
  key `> cursor`, take up to `limit`, set `NextCursor` to the last kept key,
  `HasMore` when more filtered rows remain. Nil cursor starts at the first row.
- `NormalizeShape`: replace single-quoted literals with `?` **first**, then
  digit sequences (decimals included) with `?` — order matters so digits
  inside strings aren't double-replaced. `DetectRepeats` groups by explicit
  `Shape` if set, else the normalized SQL, filters by `minCount`, and sorts
  by count descending then shape ascending.

## Level 3 — Concrete Pseudocode & Subtle Pitfalls

```text
usable(index, preds):
    eq = {c | pred (c,=)};  rng = {c | pred (c, range-op)}
    out = []
    for col in index.Columns:
        if col in eq:  out.append(col); continue
        if col in rng: out.append(col)
        break                      // a range or a miss ends the prefix
    return out

choosePlan:
    est = rowCount * selectivity(all preds)          // always reported
    if 2*log2(rowCount+1) + est >= rowCount: return seqPlan   // index not cheaper
    best = usable index with lowest cost             // ties: longer prefix wins
    if none usable: return seqPlan
```

Pitfalls:
- A range on the *first* column is usable with prefix `[a]` only — don't
  require equality-first, just stop after the range.
- `<>` is **not** a range predicate for seeking: `a <> 5` cannot seek (it
  matches almost everything — that's why its selectivity factor is `0.9`).
- Low-selectivity equality (e.g. NDV = 1, so `est ≈ rowCount`) must fall back
  to `seq` even though the index is usable — cost, not usability, decides.
- In `NormalizeShape`, `'a1b2'` must become a single `?`, not `?a?b?`. And in
  keyset pagination, the cursor is exclusive (`>`, not `>=`) or pages overlap.
