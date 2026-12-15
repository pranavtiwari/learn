"""Lesson 00-01 Reference Solution: Clean Code, Modularity & API Design.

Pure domain objects (LineItem, Order, discount policies) sit apart from the
I/O boundaries (Inventory, PaymentGateway). OrderService depends on the
protocols, not on concrete infrastructure, so tests can substitute recording
fakes. Domain invariants are enforced at construction: an invalid Order
cannot be represented.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Iterable, Protocol


class OrderError(ValueError):
    """Raised when an order (or its parts) is invalid."""


class InsufficientStock(Exception):
    """Raised by an Inventory when a reservation cannot be satisfied."""


class PaymentDeclined(Exception):
    """Raised by a PaymentGateway when a charge is declined."""


class CustomerTier(Enum):
    STANDARD = "standard"
    PREMIUM = "premium"


@dataclass(frozen=True)
class LineItem:
    sku: str
    quantity: int
    unit_price_cents: int

    def __post_init__(self) -> None:
        if not isinstance(self.sku, str) or not self.sku.strip():
            raise OrderError("sku must be a non-empty string")
        if self.quantity <= 0:
            raise OrderError("quantity must be > 0")
        if self.unit_price_cents < 0:
            raise OrderError("unit_price_cents must be >= 0")

    @property
    def line_total_cents(self) -> int:
        return self.quantity * self.unit_price_cents


class DiscountPolicy(Protocol):
    """Boundary contract: how much discount applies to a subtotal."""

    def discount_cents(self, subtotal_cents: int, tier: CustomerTier) -> int:
        ...


class StandardDiscount:
    """No-discount policy (stateless)."""

    def discount_cents(self, subtotal_cents: int, tier: CustomerTier) -> int:
        return 0


class PremiumDiscount:
    """10% discount policy (stateless, floored to whole cents).

    The caller selects this policy (e.g. for a premium segment); the policy
    itself grants 10% of whatever subtotal it is given. The ``tier``
    argument is part of the protocol so tier-aware policies can use it.
    """

    def discount_cents(self, subtotal_cents: int, tier: CustomerTier) -> int:
        return subtotal_cents // 10


@dataclass(frozen=True)
class Order:
    order_id: str
    customer_id: str
    tier: CustomerTier
    items: tuple[LineItem, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.order_id, str) or not self.order_id.strip():
            raise OrderError("order_id must be a non-empty string")
        if not isinstance(self.customer_id, str) or not self.customer_id.strip():
            raise OrderError("customer_id must be a non-empty string")
        if not self.items:
            raise OrderError("items must be non-empty")

    @classmethod
    def create(
        cls,
        order_id: str,
        customer_id: str,
        tier: CustomerTier,
        items: Iterable[LineItem],
    ) -> "Order":
        return cls(
            order_id=order_id,
            customer_id=customer_id,
            tier=tier,
            items=tuple(items),
        )

    @property
    def subtotal_cents(self) -> int:
        return sum(item.line_total_cents for item in self.items)

    def total_cents(self, policy: DiscountPolicy | None = None) -> int:
        if policy is None:
            policy = StandardDiscount()
        discount = policy.discount_cents(self.subtotal_cents, self.tier)
        return self.subtotal_cents - discount


class Inventory(Protocol):
    """Boundary contract for stock reservations (side effect: I/O)."""

    def reserve(self, sku: str, quantity: int) -> None:
        ...


class PaymentGateway(Protocol):
    """Boundary contract for charging a customer (side effect: I/O)."""

    def charge(self, amount_cents: int, payment_token: str) -> str:
        ...


@dataclass(frozen=True)
class Receipt:
    order_id: str
    amount_cents: int
    payment_ref: str
    status: str = "paid"


class OrderService:
    """Coordinates the domain object with inventory and payment boundaries.

    Collaborators are injected against the Inventory / PaymentGateway
    protocols. ``place_order`` reserves every line FIRST — if any
    reservation fails with InsufficientStock the exception propagates and
    no charge is attempted. Only then is the (discounted) total charged;
    PaymentDeclined likewise propagates. Note: if the charge fails after a
    successful reservation, this lesson propagates the error and leaves
    cancellation/compensation (releasing reservations, refunds) out of
    scope — see README.
    """

    def __init__(
        self,
        inventory: Inventory,
        payments: PaymentGateway,
        discount_policy: DiscountPolicy | None = None,
    ) -> None:
        self._inventory = inventory
        self._payments = payments
        self._discount_policy = discount_policy

    def place_order(self, order: Order, payment_token: str) -> Receipt:
        if not isinstance(payment_token, str) or not payment_token.strip():
            raise OrderError("payment_token must be a non-empty string")

        for item in order.items:
            self._inventory.reserve(item.sku, item.quantity)

        amount_cents = order.total_cents(self._discount_policy)
        payment_ref = self._payments.charge(amount_cents, payment_token)
        return Receipt(
            order_id=order.order_id,
            amount_cents=amount_cents,
            payment_ref=payment_ref,
            status="paid",
        )
