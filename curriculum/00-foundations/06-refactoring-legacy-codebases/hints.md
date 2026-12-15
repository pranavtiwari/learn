# Hints for 00-06: Reading & Refactoring Legacy Codebases

## Level 1 — Characterize Before You Touch Anything

The legacy function is already correct by definition: it *is* the specification. Read `legacy_total` in the starter and list its rules before writing any new code — subtotal, the `>= 10000` discount gate, floored tax on `subtotal - discount`, unknown-kind check first. Two quirks are easy to "clean up" by accident and must be preserved: a zero-quantity line is legal (so `LineItem` requires `quantity >= 0`, not `> 0`), and an unknown kind raises even for empty lines. The golden totals in the tests were hand-computed from these rules; your refactor must reproduce them, not fix them.

## Level 2 — Seams: Where the Globals Go

Replace each hard-coded global with an injected collaborator or parameter, defaulting to the legacy value so behaviour is unchanged: `TAX_RATES` becomes `DefaultTaxPolicy(rates=None)` (copy the mapping, look up the kind, `int(taxable * rate)`, `ValueError` if unknown); `DISCOUNT_THRESHOLD_CENTS` / `DISCOUNT_RATE` become `PricingEngine` constructor parameters. `PricingEngine.price` then mirrors the legacy arithmetic step for step — materialise `lines` to a tuple, sum `line_total_cents`, floored discount only at/above the threshold, tax via the policy called *unconditionally* (that is what makes unknown kinds raise on an empty cart too), and build the frozen `Invoice`. Validate `LineItem` in `__post_init__` (stripped non-empty `sku`, `quantity >= 0`, `unit_cents >= 0`, all `ValueError`) so invalid lines can never reach the engine.

## Level 3 — Sequence the Service, Prove Parity

`BillingService.bill` is three injected calls in order: `invoice = engine.price(...)`, `store.save(invoice)`, `notifier.notify(invoice)` only if a notifier was injected, then return the invoice. Pricing first means an unknown kind raises before anything is saved or notified — the recording-fake tests assert exactly that order and that failure leaves the event log empty. To check your own parity beyond the suite, run the boundary matrix by hand: subtotals 9999 / 10000 / 10001 × standard/premium/exempt, comparing `engine.price(...).total_cents` against `legacy_total(...)` — they must agree on every cell, including the floored-tax cells (9999 standard → tax 1999, no discount → 11998).
