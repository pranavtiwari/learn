# Hints for 19-02: Interaction Laws: Fitts's Law, Hick's Law & Working Memory

## Level 1 — Two Logarithms, One Geometry Type

Everything reduces to `math.log2`: Fitts uses the Shannon form
`log2(D/W + 1)` (so D=0 gives 0, not -inf), Hick uses `per_bit * log2(n + 1)`
(so 1/3/7/15 choices give exact multiples). The only geometry you need is a
frozen `Rect` with a `center` property; distance is `math.hypot` from the
start point to that centre, and effective width is `min(width, height)`.

## Level 2 — Validation Before Arithmetic

Reject `width <= 0`, negative/non-finite distances, negative `a`/`b`, and
`n_choices < 1` *before* touching `log2` — `log2(0)` and negative ratios would
otherwise produce `math domain error` or silently wrong signs. For menus,
count visible options first: Hick time and the 7±2 checks use the visible
count only, while hidden options raise the recall violation only when there
is no disclosure control.

## Level 3 — Boundary Semantics to Get Right

Exactly 24px passes (`< 24` fails), exactly 9 visible choices warns but does
not violate, 10 violates. An icon-only option with a blank label collects
*both* `unlabeled-choice` and `icon-only-without-label`. Aggregate violations
for `analyze_interface` keep the `"target:<id>:..."` / `"menu:<name>:..."`
prefixes verbatim, and `slowest_target_id` breaks (rare) ties by first
occurrence — use `max` with a key, which keeps the first maximum.
