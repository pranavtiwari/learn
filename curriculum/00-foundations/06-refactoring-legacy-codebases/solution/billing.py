"""Lesson 00-06 Reference Solution: Refactoring Legacy Codebases — billing.

``legacy_total`` is the tangled baseline. The clean refactor below keeps its
behaviour bit-for-bit (see the characterization tests) while replacing the
globals and inline arithmetic with injected seams: validated ``LineItem``s,
a ``TaxPolicy`` protocol with a ``DefaultTaxPolicy``, a pure
``PricingEngine``, and a ``BillingService`` that sequences the
``InvoiceStore`` / ``Notifier`` boundaries. No globals are read on the new
path and nothing prints.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping, Protocol


# ---------------------------------------------------------------------------
# Legacy baseline — IMPLEMENTED. Do not change its behaviour: characterization
# (golden-master) tests pin these exact totals, including the odd corners.
# ---------------------------------------------------------------------------

TAX_RATES: dict[str, float] = {
    "standard": 0.20,
    "premium": 0.10,
    "exempt": 0.0,
}
DISCOUNT_THRESHOLD_CENTS = 10000
DISCOUNT_RATE = 0.05


def legacy_total(
    lines: Iterable[tuple[str, int, int]], customer_kind: str
) -> int:
    """Tangled legacy pricing. Each line is ``(sku, quantity, unit_cents)``.

    Rules (characterized exactly, quirks included):

    - unknown ``customer_kind`` -> ``ValueError`` (checked first, even for
      empty ``lines``);
    - negative quantity or unit price on any line -> ``ValueError``;
    - ``subtotal = sum(quantity * unit_cents)`` (a zero-quantity line is
      legal and contributes 0);
    - ``discount = 5% of subtotal, floored, if subtotal >= 10000 else 0``;
    - ``tax`` is floored tax on ``subtotal - discount`` at the kind's rate
      (standard 20%, premium 10%, exempt 0%);
    - ``total = subtotal - discount + tax``; empty ``lines`` -> 0.
    """
    if customer_kind not in TAX_RATES:
        raise ValueError(f"unknown customer_kind: {customer_kind!r}")
    subtotal = 0
    for sku, quantity, unit_cents in lines:
        if quantity < 0:
            raise ValueError("quantity must be >= 0")
        if unit_cents < 0:
            raise ValueError("unit_cents must be >= 0")
        subtotal += quantity * unit_cents
    discount = (
        int(subtotal * DISCOUNT_RATE)
        if subtotal >= DISCOUNT_THRESHOLD_CENTS
        else 0
    )
    taxable = subtotal - discount
    tax = int(taxable * TAX_RATES[customer_kind])
    return taxable + tax


# ---------------------------------------------------------------------------
# Clean refactor — behaviour-preserving extraction behind seams.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LineItem:
    sku: str
    quantity: int
    unit_cents: int

    def __post_init__(self) -> None:
        if not isinstance(self.sku, str) or not self.sku.strip():
            raise ValueError("sku must be a non-empty string")
        # quantity == 0 is legal: the legacy code accepts zero-quantity
        # lines (they contribute 0), so parity requires >= 0, not > 0.
        if self.quantity < 0:
            raise ValueError("quantity must be >= 0")
        if self.unit_cents < 0:
            raise ValueError("unit_cents must be >= 0")

    @property
    def line_total_cents(self) -> int:
        return self.quantity * self.unit_cents


@dataclass(frozen=True)
class Invoice:
    customer_kind: str
    lines: tuple[LineItem, ...]
    subtotal_cents: int
    discount_cents: int
    tax_cents: int
    total_cents: int


class TaxPolicy(Protocol):
    """Boundary contract: tax on a taxable amount for a customer kind."""

    def tax_cents(self, customer_kind: str, taxable_cents: int) -> int:
        ...


class DefaultTaxPolicy:
    """Floor-tax policy over a rates mapping (default: the legacy rates)."""

    def __init__(self, rates: Mapping[str, float] | None = None) -> None:
        self._rates = dict(TAX_RATES) if rates is None else dict(rates)

    def tax_cents(self, customer_kind: str, taxable_cents: int) -> int:
        if customer_kind not in self._rates:
            raise ValueError(f"unknown customer_kind: {customer_kind!r}")
        return int(taxable_cents * self._rates[customer_kind])


class PricingEngine:
    """Pure pricing: same arithmetic as ``legacy_total``, seams injected.

    The defaults reproduce the legacy constants (threshold 10000, rate 5%,
    standard/premium/exempt tax rates); collaborators may override them
    without touching this logic. ``price`` must match ``legacy_total`` on
    every input, including empty input (an all-zeros ``Invoice``).
    """

    def __init__(
        self,
        tax_policy: TaxPolicy | None = None,
        discount_threshold_cents: int = DISCOUNT_THRESHOLD_CENTS,
        discount_rate: float = DISCOUNT_RATE,
    ) -> None:
        self._tax_policy: TaxPolicy = (
            tax_policy if tax_policy is not None else DefaultTaxPolicy()
        )
        self._discount_threshold_cents = discount_threshold_cents
        self._discount_rate = discount_rate

    def price(
        self, lines: Iterable[LineItem], customer_kind: str
    ) -> Invoice:
        items = tuple(lines)
        subtotal = sum(item.line_total_cents for item in items)
        discount = (
            int(subtotal * self._discount_rate)
            if subtotal >= self._discount_threshold_cents
            else 0
        )
        taxable = subtotal - discount
        # Called unconditionally so an unknown kind raises ValueError even
        # for an empty cart — exactly as the legacy baseline does.
        tax = self._tax_policy.tax_cents(customer_kind, taxable)
        return Invoice(
            customer_kind=customer_kind,
            lines=items,
            subtotal_cents=subtotal,
            discount_cents=discount,
            tax_cents=tax,
            total_cents=taxable + tax,
        )


class InvoiceStore(Protocol):
    """Boundary contract for persisting an invoice (side effect: I/O)."""

    def save(self, invoice: Invoice) -> None:
        ...


class Notifier(Protocol):
    """Boundary contract for notifying about an invoice (side effect: I/O)."""

    def notify(self, invoice: Invoice) -> None:
        ...


class InMemoryInvoiceStore:
    """In-memory ``InvoiceStore``; saved invoices accumulate in ``invoices``."""

    def __init__(self) -> None:
        self.invoices: list[Invoice] = []

    def save(self, invoice: Invoice) -> None:
        self.invoices.append(invoice)


class BillingService:
    """Coordinates pricing, storage, and notification through injected seams.

    ``bill`` prices first, then saves, then notifies (if a notifier was
    injected), then returns the invoice. If pricing raises (e.g. unknown
    customer kind) nothing is saved or notified.
    """

    def __init__(
        self,
        engine: PricingEngine,
        store: InvoiceStore,
        notifier: Notifier | None = None,
    ) -> None:
        self._engine = engine
        self._store = store
        self._notifier = notifier

    def bill(self, lines: Iterable[LineItem], customer_kind: str) -> Invoice:
        invoice = self._engine.price(lines, customer_kind)
        self._store.save(invoice)
        if self._notifier is not None:
            self._notifier.notify(invoice)
        return invoice
