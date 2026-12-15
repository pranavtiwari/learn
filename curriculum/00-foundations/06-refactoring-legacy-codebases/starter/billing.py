"""Lesson 00-06: Refactoring Legacy Codebases — billing.

The legacy baseline below (``legacy_total`` and its globals) is fully
implemented and characterises the behaviour that must be preserved. The
clean refactor (``LineItem``, ``PricingEngine``, ``BillingService``, ...)
is stubbed: every behaviour raises ``NotImplementedError``.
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
# Clean refactor — STUBBED. Implement to match ``legacy_total`` exactly.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LineItem:
    sku: str
    quantity: int
    unit_cents: int

    def __post_init__(self) -> None:
        raise NotImplementedError(
            "TODO: validate sku non-empty after strip, quantity >= 0 "
            "(0 is legal for legacy parity), unit_cents >= 0; "
            "raise ValueError otherwise"
        )

    @property
    def line_total_cents(self) -> int:
        raise NotImplementedError("TODO: return quantity * unit_cents")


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
        raise NotImplementedError("TODO: implement tax_cents")


class DefaultTaxPolicy:
    """Floor-tax policy over a rates mapping (default: the legacy rates)."""

    def __init__(self, rates: Mapping[str, float] | None = None) -> None:
        self._rates = dict(TAX_RATES) if rates is None else dict(rates)

    def tax_cents(self, customer_kind: str, taxable_cents: int) -> int:
        raise NotImplementedError(
            "TODO: look up customer_kind (ValueError if unknown) and "
            "return floored taxable_cents * rate"
        )


class PricingEngine:
    """Pure pricing: same arithmetic as ``legacy_total``, seams injected."""

    def __init__(
        self,
        tax_policy: TaxPolicy | None = None,
        discount_threshold_cents: int = 10000,
        discount_rate: float = 0.05,
    ) -> None:
        self._tax_policy = tax_policy
        self._discount_threshold_cents = discount_threshold_cents
        self._discount_rate = discount_rate

    def price(
        self, lines: Iterable[LineItem], customer_kind: str
    ) -> Invoice:
        raise NotImplementedError(
            "TODO: materialise lines to a tuple, sum the subtotal, apply "
            "the floored threshold discount, ask the tax policy for tax "
            "(DefaultTaxPolicy when none was injected), and return an "
            "Invoice matching legacy_total exactly (empty -> all zeros)"
        )


class InvoiceStore(Protocol):
    """Boundary contract for persisting an invoice (side effect: I/O)."""

    def save(self, invoice: Invoice) -> None:
        raise NotImplementedError("TODO: implement save")


class Notifier(Protocol):
    """Boundary contract for notifying about an invoice (side effect: I/O)."""

    def notify(self, invoice: Invoice) -> None:
        raise NotImplementedError("TODO: implement notify")


class InMemoryInvoiceStore:
    """In-memory ``InvoiceStore``; saved invoices accumulate in ``invoices``."""

    def __init__(self) -> None:
        self.invoices: list[Invoice] = []

    def save(self, invoice: Invoice) -> None:
        raise NotImplementedError("TODO: append invoice to self.invoices")


class BillingService:
    """Coordinates pricing, storage, and notification through injected seams."""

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
        raise NotImplementedError(
            "TODO: price via the engine, save via the store, notify via "
            "the notifier if one was injected, then return the invoice "
            "(in that order)"
        )
