# Lesson 00-01: Clean Code, Modularity & API Design

**Track:** `00-foundations` | **Difficulty:** L1 (Foundations) | **Language:** Python | **Est. Time:** 60 min

---

## 1. Why This Matters

Most production bugs are not algorithmic — they are **design** bugs. A function that silently accepts nonsense input, a class that reaches into a database, a boolean flag (`place_order(order, is_premium=True, skip_payment=False, ...)`) that multiplies every call site into a new combination to reason about: each one couples code that should be independent and hides failures until they explode somewhere far from their cause.

Three failure modes this lesson removes:

- **Coupling through concrete infrastructure.** If `OrderService` opens its own database connection and HTTP client to a payment provider, you cannot test it without a database and a network, and you cannot swap providers without editing business logic. The service is welded to its environment.
- **Boolean flags and stringly-typed input.** A `tier: str` parameter compared against `"premium"` in five places (with a typo silently meaning "no discount") is a weaker contract than an `Enum`. Flags like `apply_discount=False` force callers to know internal sequencing rules.
- **Illegal states made representable.** An `Order` that can be constructed with no customer, no items, and negative prices is a "bag of fields" — every consumer must re-validate it defensively. Pushing validation to construction means the rest of the system can *trust* the object.

The fix is a small, composable API: validated immutable domain objects, explicit typed errors, and collaborators injected against narrow protocols.

---

## 2. Core Mental Model

### Pure domain vs. I/O side effects

Split the world in two:

- **Pure domain** — data and calculations with no observable side effects: `LineItem`, `Order.subtotal_cents`, discount arithmetic. Same inputs, same outputs; trivially unit-testable, no setup.
- **I/O boundaries** — operations that touch the outside world and can fail in ways the domain cannot predict: reserving stock, charging a card. These sit behind **protocols** (`Inventory`, `PaymentGateway`) at the module edge.

`OrderService` is the thin coordinator in the middle: it sequences boundary calls (reserve everything *first*, then charge) and otherwise delegates all maths to the pure domain.

```text
  caller ──► OrderService ──► Inventory.reserve(sku, qty)   (I/O boundary)
                  │         ──► PaymentGateway.charge(...) (I/O boundary)
                  └──► Order / LineItem / DiscountPolicy   (pure domain, no I/O)
```

### Dependency injection

`OrderService(inventory, payments, discount_policy=None)` receives its collaborators rather than constructing them. Production passes real adapters; tests pass **recording fakes** that log every call — which is how the test suite asserts "no charge was attempted when stock ran out" without a database or network.

### Illegal states unrepresentable

`LineItem` and `Order` are `@dataclass(frozen=True)` with validation in `__post_init__`. Once one exists, its invariants hold forever: non-empty ids/SKU, positive quantities, non-negative prices, at least one item. Immutability (`FrozenInstanceError` on assignment) means no code path can mutate a validated order into an invalid one afterwards.

### Typed errors, not sentinel values

The module defines an explicit error model instead of returning `None`/`-1`/magic strings:

- `OrderError(ValueError)` — the caller handed us invalid data. Subclassing `ValueError` keeps it catchable by generic validation handlers.
- `InsufficientStock` — raised by an `Inventory.reserve(...)` implementation.
- `PaymentDeclined` — raised by a `PaymentGateway.charge(...)` implementation.

The service deliberately *propagates* the latter two: it cannot recover from them, and swallowing them (or returning a half-success `Receipt`) would lie to the caller. Note the deliberate scope boundary: if the charge fails *after* stock was reserved, cancellation/compensation (releasing reservations, refunds, sagas) is a real production concern but out of scope here — this lesson propagates the error so the failure is visible, not hidden.

### Protocols as boundary contracts

`DiscountPolicy`, `Inventory`, and `PaymentGateway` are `typing.Protocol` classes: they describe *what* a collaborator must do (method signatures) without prescribing *how* or forcing inheritance. Any object with the right methods qualifies — a real HTTP client, an in-memory fake, tomorrow's replacement provider.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 00-01
```

Open `work/00-01/orders.py` and implement this API (stdlib only, Python 3.9+):

### Types and errors

- `OrderError(ValueError)`, `InsufficientStock(Exception)`, `PaymentDeclined(Exception)`
- `CustomerTier(Enum)` with members `STANDARD` and `PREMIUM`

### Domain objects

- `@dataclass(frozen=True) LineItem(sku: str, quantity: int, unit_price_cents: int)`
  - Validate in `__post_init__`: `sku` non-empty after stripping, `quantity > 0`, `unit_price_cents >= 0` — otherwise raise `OrderError`.
  - `line_total_cents` property: `quantity * unit_price_cents`.
  - Money is integer cents everywhere — never floats (no `0.1 + 0.2` rounding surprises).
- `@dataclass(frozen=True) Order(order_id: str, customer_id: str, tier: CustomerTier, items: tuple[LineItem, ...])`
  - Validate: ids non-empty after stripping, `items` non-empty — otherwise `OrderError`.
  - `Order.create(order_id, customer_id, tier, items)` classmethod: accepts any `Iterable[LineItem]` (list, generator, …) and converts it to a `tuple`, so callers are not forced to build tuples by hand.
  - `subtotal_cents` property: sum of the line totals.
  - `total_cents(policy: DiscountPolicy | None = None) -> int`: subtotal minus the policy's discount; `None` means `StandardDiscount()` (no discount).

### Discount policies (stateless)

- `DiscountPolicy` protocol: `discount_cents(subtotal_cents: int, tier: CustomerTier) -> int`.
- `StandardDiscount` — always `0`.
- `PremiumDiscount` — 10% of the subtotal, floored to whole cents via integer arithmetic (`subtotal_cents // 10`). The caller selects the policy (e.g. for a premium segment); the `tier` parameter exists so tier-aware policies can use it.

### I/O boundaries (protocols)

- `Inventory.reserve(sku: str, quantity: int) -> None` — may raise `InsufficientStock`.
- `PaymentGateway.charge(amount_cents: int, payment_token: str) -> str` — returns a payment reference; may raise `PaymentDeclined`.

### Result and service

- `@dataclass(frozen=True) Receipt(order_id: str, amount_cents: int, payment_ref: str, status: str = "paid")`
- `OrderService(inventory, payments, discount_policy=None)` with `place_order(order: Order, payment_token: str) -> Receipt`:
  1. Validate `payment_token` is non-empty (after stripping), else `OrderError` — *before* any side effect.
  2. Reserve **every** line via `inventory.reserve(...)` FIRST. If any reservation raises `InsufficientStock`, it propagates and `payments.charge` must NOT have been called.
  3. Charge `order.total_cents(discount_policy)` (the injected policy, or the standard default). `PaymentDeclined` propagates. (Compensation for reservations made before a declined charge is out of scope — see §2.)
  4. Return a `Receipt` carrying the order id, charged amount, and payment reference.

Run the automated test suite:

```bash
./learn test 00-01
```

The tests use recording fakes (a shared event log) to assert reserve-before-charge ordering, charge amounts, and that failures happen *before* downstream side effects — not just final return values.

---

## 4. Further Reading

- Robert C. Martin, *Clean Code: A Handbook of Agile Software Craftsmanship* (Prentice Hall, 2008) — naming, functions, and error handling.
- Martin Fowler, *Refactoring: Improving the Design of Existing Code*, 2nd edition (Addison-Wesley, 2019) — replacing conditionals/flags with polymorphism and explicit parameters.
- Eric Evans, *Domain-Driven Design: Tackling Complexity in the Heart of Software* (Addison-Wesley, 2003) — entities, value objects, and ubiquitous language.
- Michael Feathers, *Working Effectively with Legacy Code* (Prentice Hall, 2004) — seams and dependency injection for testability.
