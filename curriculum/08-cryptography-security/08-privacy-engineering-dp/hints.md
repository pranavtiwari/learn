# Hints for 08-08: Privacy Engineering: PII Redaction & Differential Privacy (ε-DP)

## Level 1 — Detect First, Then Redact Right-to-Left

- Collect *candidates* from every pattern first; do not redact pattern-by-pattern. Sort candidates by `(start, -length)` and greedily accept those that overlap nothing already accepted — this resolves email-vs-phone and card-vs-phone clashes deterministically.
- Credit-card spans must pass `luhn_valid` on the digits-only normalization; a Luhn failure means "not a card", so drop the candidate entirely (do not fall back to matching a phone inside it).
- When rewriting text, apply replacements from the *rightmost* span leftwards, or every earlier offset shifts. Assign tokenize-mode tokens in left-to-right first-appearance order *before* rewriting.

## Level 2 — Grouping, Token State, and Budget Accounting

- k-anonymity/l-diversity are one grouping pass: key = `tuple(rec.get(q) for q in quasi_identifiers)` (missing key → `None` group), then count members (k) or distinct sensitive values (l) per group. Violating keys are returned sorted; empty records are vacuously k-anonymous with `min_group_size == 0`.
- `Redactor` token state is per instance: a `dict[(kind, value)] -> token` plus a per-kind counter. `redact_obj` must reuse that same state (tokenize mode) so pseudonyms are consistent across the whole structure, and must build new containers rather than mutating the input.
- The accountant is checked *before* it is incremented: validate `math.isfinite(x) and x > 0` on `epsilon_total`, `epsilon`, `scale`, `lower < upper`, and `edges` (remember `float('nan') <= 0` is `False`!). Use relative `math.isclose(new_spent, total, rel_tol=1e-12, abs_tol=0.0)` instead of a flat `+ 1e-12` slack so tiny budgets like `1e-13` cannot be exceeded. A failed query must never mutate `accountant.spent` or draw from `rng`.

## Level 3 — Laplace Inverse CDF, Clamping, and Bounded-DP Sensitivity

- Inverse CDF with `u = rng.random() - 0.5` in (−0.5, 0.5): `x = -scale * sign(u) * ln(1 - 2|u|)` (return 0.0 at `u == 0`). Note Mironov's (2012) float64 LSB caveat: naive IEEE-754 inverse-CDF sampling leaks low-order mantissa bits in production.
- Bounded (replace-one) DP assumes a fixed public `n`: `sum_query` and `mean_query` **must clamp** every record value to `[lower, upper]` before summing (`Δ = upper − lower` for sum, `(upper − lower) / n` for mean).
- Histogram = bounded sensitivity `Δ = 2` + parallel composition: replacing one record can decrement one bin and increment another, so each bin uses scale `2.0 / ε`, while `epsilon` is spent **once** across all disjoint bins.
