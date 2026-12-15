# Lesson 00-06: Reading & Refactoring Legacy Codebases — Characterization Tests & Seams

**Track:** `00-foundations` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 75 min
**Prerequisite:** 00-02, 00-03

---

## 1. Why This Matters

Legacy code is usually described as "code without tests" — the part that matters is not the age of the code but that nobody can say, with evidence, what it currently does. A tangled billing function that reads globals, prints, and mixes arithmetic with I/O cannot be changed safely: any edit risks silently altering totals that customers, invoices, and tax filings already depend on.

The safe sequence is the opposite of "rewrite it cleanly and hope": (1) **characterize** the existing behaviour with golden-master tests, (2) **introduce seams** — places where behaviour can be substituted without editing the code under test, (3) **extract** the new implementation behind those seams in small, behaviour-preserving steps (the *strangler fig* pattern), and (4) keep the characterization suite green throughout, so every step is proven not to have changed observable behaviour. Only once parity is locked down do you get to improve the design, add features, or delete the old path.

---

## 2. Core Mental Model

### Characterization (golden-master) tests

A characterization test does not assert what the code *should* do; it records what the code *does*, quirks included, by running it on chosen inputs and hardcoding the outputs. Those snapshots become the safety net: after each refactor step, the same suite must still pass unchanged. Probe the boundaries you suspect are load-bearing — here, the exact discount threshold (9999 / 10000 / 10001 cents), floored tax, zero-quantity lines, empty input, and unknown customer kinds.

### Seams: object seams and link seams

A **seam** is a place where you can alter behaviour without editing the code in that place (Michael Feathers, *Working Effectively with Legacy Code*). Two kinds matter here:

- **Object seam** — swap a collaborator object at runtime: `BillingService` receives its engine, store, and notifier through the constructor, against the `InvoiceStore` / `Notifier` protocols. Tests inject recording fakes; production injects real adapters. No code in the service changes.
- **Link seam** — decide *how a symbol is bound* at build/import time: replacing a hard-coded global lookup (`TAX_RATES[kind]` inside the function) with an injected `TaxPolicy` (`DefaultTaxPolicy` by default) moves that binding to the composition site, where it can be varied per call.

```text
LEGACY (tangled, globals + printing)          REFACTORED (seams, strangler fig)

caller --> legacy_total(lines, kind)          caller --> BillingService.bill(lines, kind)
              |  reads TAX_RATES global                      |  (injected seams only)
              |  reads DISCOUNT_* globals                    +--> PricingEngine.price(...)   pure
              v                                                    |    +--> TaxPolicy.tax_cents (object seam:
        total (no I/O seam,                                         |         DefaultTaxPolicy by default)
        nothing substitutable)                                     +--> InvoiceStore.save(...)  I/O boundary
                                                                     +--> Notifier.notify(...)    I/O boundary (optional)
strangler: keep legacy_total as the golden oracle; grow the new path
behind BillingService; delete the legacy path only once parity holds.
```

### The strangler fig, stepwise

1. Write characterization tests against the legacy entry point; commit them green.
2. Introduce a seam at one hard-coded dependency (e.g. the tax lookup), keeping the default behaviour identical.
3. Extract pure pieces (validated `LineItem`, discount arithmetic) behind the seam; re-run characterization tests after *each* extraction.
4. Route the new path (`PricingEngine` → `BillingService`) alongside the old one, asserting equal totals on a parity matrix; only then retire the legacy function.

Refactoring means *behaviour-preserving* restructuring: if a step changes any golden total, the step is wrong — revert it, not the test.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 00-06
```

Open `work/00-06/billing.py`. The legacy baseline (`TAX_RATES`, `DISCOUNT_THRESHOLD_CENTS = 10000`, `DISCOUNT_RATE = 0.05`, `legacy_total`) is already implemented — it is the oracle, not the exercise. Implement the clean refactor so it matches the legacy rules **exactly**:

**Legacy rules (characterize, then preserve):**
- Each line is `(sku, quantity, unit_cents)`; `subtotal = sum(quantity * unit_cents)`.
- Unknown `customer_kind` → `ValueError` (checked first, even for empty lines); negative quantity or unit price → `ValueError`; empty lines → `0`.
- Discount: 5% of subtotal, floored (`int(subtotal * 0.05)`), only if `subtotal >= 10000`; otherwise 0.
- Tax: floored rate on `subtotal - discount` — standard 0.20, premium 0.10, exempt 0.0.
- Total: `subtotal - discount + tax`. Zero-quantity lines are legal and contribute 0.

**Clean API to implement:**
1. `@dataclass(frozen=True) LineItem(sku: str, quantity: int, unit_cents: int)` — validate in `__post_init__`: `sku` non-empty after stripping, `quantity >= 0` (zero allowed, for legacy parity), `unit_cents >= 0`; else `ValueError`. Property `line_total_cents` = `quantity * unit_cents`.
2. `@dataclass(frozen=True) Invoice(customer_kind: str, lines: tuple[LineItem, ...], subtotal_cents: int, discount_cents: int, tax_cents: int, total_cents: int)`.
3. `TaxPolicy` protocol: `tax_cents(customer_kind: str, taxable_cents: int) -> int`. `DefaultTaxPolicy(rates: Mapping[str, float] | None = None)` — default rates exactly the legacy mapping; floored tax; unknown kind → `ValueError`.
4. `PricingEngine(tax_policy=None, discount_threshold_cents=10000, discount_rate=0.05)` with `price(lines: Iterable[LineItem], customer_kind: str) -> Invoice` — defaults reproduce legacy behaviour; empty input → all-zero `Invoice` with `lines == ()`; unknown kind → `ValueError`. Its total must equal `legacy_total` on every input.
5. `InvoiceStore` protocol (`save(invoice) -> None`) and `Notifier` protocol (`notify(invoice) -> None`); `InMemoryInvoiceStore` with an `invoices` list attribute that `save` appends to.
6. `BillingService(engine, store, notifier=None)` with `bill(lines, customer_kind) -> Invoice`: price → save → notify (only if a notifier was injected) → return the invoice. No globals, no printing on the new path.

Run the test suite:

```bash
./learn test 00-06
```

The suite contains hardcoded golden totals for the legacy code, a parity matrix (engine vs. legacy, including the 9999/10000/10001 boundary and every customer kind), validation-error parity, and recording-fake tests asserting save-before-notify ordering.

---

## 4. Further Reading

- Michael Feathers, *Working Effectively with Legacy Code* (Prentice Hall, 2004) — characterization tests, seams (object/link/preprocessing), and safe change under no tests.
- Martin Fowler, *Refactoring: Improving the Design of Existing Code*, 2nd edition (Addison-Wesley, 2019) — behaviour-preserving restructuring steps and when *not* to refactor.
- Martin Fowler, "StranglerFigApplication" (martinfowler.com/bliki) — incrementally replacing a legacy system behind a facade instead of a risky big-bang rewrite.
- Jez Humble & David Farley, *Continuous Delivery* (Addison-Wesley, 2010) — keeping the characterization suite green as the deploy gate for legacy change.
