# Hints for 00-01: Clean Code, Modularity & API Design

## Level 1 — Make Illegal States Unrepresentable

Put validation in `__post_init__` on the frozen dataclasses `LineItem` and `Order`. Check stripped strings with `not s.strip()` and raise `OrderError` (a `ValueError`) for empty ids/SKU, empty items, `quantity <= 0`, or negative prices. If construction rejects bad data, `subtotal_cents` and the service never need to re-check it. Keep all money in integer cents.

## Level 2 — Policies Behind a Protocol

Define `DiscountPolicy` as a `typing.Protocol` with `discount_cents(subtotal_cents, tier)`. `StandardDiscount` returns `0`; `PremiumDiscount` returns `subtotal_cents // 10` (integer floor — 10% of 999 is 99). `Order.total_cents(policy=None)` substitutes `StandardDiscount()` when `policy is None`, then returns `subtotal - policy.discount_cents(subtotal, self.tier)`. `Order.create` is a thin classmethod: `return cls(..., items=tuple(items))`.

## Level 3 — Sequence the Side Effects

In `OrderService.place_order`: (1) reject an empty/whitespace `payment_token` with `OrderError` before touching any collaborator; (2) loop over `order.items` calling `inventory.reserve(sku, quantity)` for every line — let `InsufficientStock` propagate, since the charge has not happened yet; (3) only then call `payments.charge(order.total_cents(self._discount_policy), payment_token)` and wrap the result in a `Receipt`. The order of those steps is the whole lesson: reserve-before-charge is what the recording-fake tests assert.
