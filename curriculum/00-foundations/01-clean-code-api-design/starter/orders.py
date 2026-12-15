"""Lesson 00-01: Clean Code, Modularity & API Design — order placement.

Implement the public API documented in README.md. This starter compiles and
imports cleanly, but every behaviour raises ``NotImplementedError``.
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
        raise NotImplementedError(
            "TODO: validate sku (non-empty after strip), quantity > 0, "
            "unit_price_cents >= 0; raise OrderError otherwise"
        )

    @property
    def line_total_cents(self) -> int:
        raise NotImplementedError("TODO: return quantity * unit_price_cents")


class DiscountPolicy(Protocol):
    """Boundary contract: how much discount applies to a subtotal."""

    def discount_cents(self, subtotal_cents: int, tier: CustomerTier) -> int:
        raise NotImplementedError("TODO: implement discount_cents")


class StandardDiscount:
    """No-discount policy (stateless)."""

    def discount_cents(self, subtotal_cents: int, tier: CustomerTier) -> int:
        raise NotImplementedError("TODO: return 0")


class PremiumDiscount:
    """10% discount policy (stateless, floored to whole cents)."""

    def discount_cents(self, subtotal_cents: int, tier: CustomerTier) -> int:
        raise NotImplementedError("TODO: return 10% of subtotal_cents, floored")


@dataclass(frozen=True)
class Order:
    order_id: str
    customer_id: str
    tier: CustomerTier
    items: tuple[LineItem, ...]

    def __post_init__(self) -> None:
        raise NotImplementedError(
            "TODO: validate order_id/customer_id non-empty (after strip) "
            "and items non-empty; raise OrderError otherwise"
        )

    @classmethod
    def create(
        cls,
        order_id: str,
        customer_id: str,
        tier: CustomerTier,
        items: Iterable[LineItem],
    ) -> "Order":
        raise NotImplementedError("TODO: convert items to a tuple and construct Order")

    @property
    def subtotal_cents(self) -> int:
        raise NotImplementedError("TODO: sum the line totals")

    def total_cents(self, policy: DiscountPolicy | None = None) -> int:
        raise NotImplementedError(
            "TODO: subtotal minus policy discount (default StandardDiscount)"
        )


class Inventory(Protocol):
    """Boundary contract for stock reservations (side effect: I/O)."""

    def reserve(self, sku: str, quantity: int) -> None:
        raise NotImplementedError("TODO: implement reserve")


class PaymentGateway(Protocol):
    """Boundary contract for charging a customer (side effect: I/O)."""

    def charge(self, amount_cents: int, payment_token: str) -> str:
        raise NotImplementedError("TODO: implement charge, returning a payment ref")


@dataclass(frozen=True)
class Receipt:
    order_id: str
    amount_cents: int
    payment_ref: str
    status: str = "paid"


class OrderService:
    """Coordinates the domain object with inventory and payment boundaries."""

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
        raise NotImplementedError(
            "TODO: validate payment_token, reserve every line FIRST, "
            "then charge the discounted total and return a Receipt"
        )
