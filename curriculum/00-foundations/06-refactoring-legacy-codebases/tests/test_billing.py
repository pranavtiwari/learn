"""Tests for lesson 00-06: characterization + clean-refactor parity.

The legacy tests are golden-master characterization tests: every total below
was hand-computed from the legacy rules and hardcoded, so they pin the
existing behaviour (including quirks such as zero-quantity lines and the
exact 10000-cent discount boundary) independently of any implementation.
The refactor tests then assert the clean API reproduces those totals.
"""

from __future__ import annotations

import unittest

from billing import (
    BillingService,
    DefaultTaxPolicy,
    InMemoryInvoiceStore,
    Invoice,
    LineItem,
    PricingEngine,
    legacy_total,
)


def to_items(lines):
    return [LineItem(sku, qty, unit) for sku, qty, unit in lines]


class TestLegacyCharacterization(unittest.TestCase):
    """Golden-master totals for the untouched legacy baseline."""

    def test_standard_below_threshold(self):
        # subtotal 1000, no discount, tax 20% of 1000 = 200 -> 1200
        self.assertEqual(legacy_total([("A", 2, 500)], "standard"), 1200)

    def test_premium_over_threshold(self):
        # subtotal 20000, discount 5% = 1000, taxable 19000,
        # tax 10% = 1900 -> 20900
        self.assertEqual(legacy_total([("A", 10, 2000)], "premium"), 20900)

    def test_exempt_over_threshold(self):
        # subtotal 20500, discount 1025, taxable 19475, tax 0 -> 19475
        lines = [("A", 10, 2000), ("B", 5, 100)]
        self.assertEqual(legacy_total(lines, "exempt"), 19475)

    def test_empty_lines_is_zero_for_every_kind(self):
        for kind in ("standard", "premium", "exempt"):
            with self.subTest(kind=kind):
                self.assertEqual(legacy_total([], kind), 0)

    def test_zero_quantity_line_is_legal_and_contributes_zero(self):
        lines = [("A", 0, 9999), ("B", 1, 1000)]
        self.assertEqual(legacy_total(lines, "standard"), 1200)
        self.assertEqual(legacy_total([("A", 0, 500)], "standard"), 0)

    def test_discount_boundary_just_below(self):
        # subtotal 9999 (< 10000): no discount, tax floor(9999*0.20)=1999
        self.assertEqual(legacy_total([("A", 1, 9999)], "standard"), 11998)

    def test_discount_boundary_exactly_at_threshold(self):
        # subtotal 10000: discount 500, taxable 9500, tax 1900 -> 11400
        self.assertEqual(legacy_total([("A", 1, 10000)], "standard"), 11400)

    def test_discount_boundary_just_above(self):
        # subtotal 10001: discount floor(500.05)=500, taxable 9501,
        # tax floor(1900.2)=1900 -> 11401
        self.assertEqual(legacy_total([("A", 1, 10001)], "standard"), 11401)

    def test_tax_is_floored(self):
        # subtotal 999, no discount, tax floor(999*0.20)=199 -> 1198
        self.assertEqual(legacy_total([("A", 3, 333)], "standard"), 1198)

    def test_unknown_kind_raises(self):
        with self.assertRaises(ValueError):
            legacy_total([("A", 1, 100)], "wholesale")
        # Kind is validated first, even when there is nothing to price.
        with self.assertRaises(ValueError):
            legacy_total([], "wholesale")

    def test_negative_quantity_raises(self):
        with self.assertRaises(ValueError):
            legacy_total([("A", -1, 100)], "standard")

    def test_negative_unit_cents_raises(self):
        with self.assertRaises(ValueError):
            legacy_total([("A", 1, -100)], "standard")

    def test_accepts_a_generator_of_lines(self):
        lines = (line for line in [("A", 2, 500)])
        self.assertEqual(legacy_total(lines, "standard"), 1200)


class TestLineItem(unittest.TestCase):
    def test_valid_line_and_line_total(self):
        item = LineItem("SKU-1", 3, 250)
        self.assertEqual(item.line_total_cents, 750)

    def test_zero_quantity_is_legal_for_legacy_parity(self):
        item = LineItem("SKU-1", 0, 250)
        self.assertEqual(item.line_total_cents, 0)

    def test_empty_or_whitespace_sku_raises(self):
        for sku in ("", "   "):
            with self.subTest(sku=sku), self.assertRaises(ValueError):
                LineItem(sku, 1, 100)

    def test_negative_quantity_raises(self):
        with self.assertRaises(ValueError):
            LineItem("SKU-1", -1, 100)

    def test_negative_unit_cents_raises(self):
        with self.assertRaises(ValueError):
            LineItem("SKU-1", 1, -1)

    def test_zero_unit_cents_is_legal(self):
        self.assertEqual(LineItem("SKU-1", 2, 0).line_total_cents, 0)


class TestDefaultTaxPolicy(unittest.TestCase):
    def test_default_rates_are_floored(self):
        policy = DefaultTaxPolicy()
        self.assertEqual(policy.tax_cents("standard", 1000), 200)
        self.assertEqual(policy.tax_cents("premium", 1000), 100)
        self.assertEqual(policy.tax_cents("exempt", 1000), 0)

    def test_default_rates_floor_fractional_cents(self):
        policy = DefaultTaxPolicy()
        self.assertEqual(policy.tax_cents("standard", 9999), 1999)
        self.assertEqual(policy.tax_cents("premium", 9999), 999)

    def test_unknown_kind_raises(self):
        with self.assertRaises(ValueError):
            DefaultTaxPolicy().tax_cents("wholesale", 1000)

    def test_custom_rates_replace_the_defaults(self):
        policy = DefaultTaxPolicy({"standard": 0.5})
        self.assertEqual(policy.tax_cents("standard", 1000), 500)
        with self.assertRaises(ValueError):
            policy.tax_cents("premium", 1000)


class TestPricingEngineParity(unittest.TestCase):
    """The clean engine must reproduce legacy_total on every input."""

    CASES = [
        ([("A", 2, 500)], "standard"),
        ([("A", 10, 2000)], "premium"),
        ([("A", 10, 2000), ("B", 5, 100)], "exempt"),
        ([], "standard"),
        ([], "premium"),
        ([], "exempt"),
        ([("A", 0, 9999), ("B", 1, 1000)], "standard"),
        ([("A", 3, 333)], "standard"),
        ([("A", 1, 9999)], "standard"),
        ([("A", 1, 10000)], "standard"),
        ([("A", 1, 10001)], "standard"),
        ([("A", 1, 9999)], "premium"),
        ([("A", 1, 10000)], "premium"),
        ([("A", 1, 10001)], "premium"),
        ([("A", 1, 9999)], "exempt"),
        ([("A", 1, 10000)], "exempt"),
        ([("A", 1, 10001)], "exempt"),
        ([("A", 7, 1234), ("B", 3, 77), ("C", 0, 50)], "premium"),
        ([("A", 7, 1234), ("B", 3, 77)], "standard"),
    ]

    def test_engine_total_matches_legacy_everywhere(self):
        engine = PricingEngine()
        for raw_lines, kind in self.CASES:
            with self.subTest(lines=raw_lines, kind=kind):
                invoice = engine.price(to_items(raw_lines), kind)
                self.assertEqual(
                    invoice.total_cents, legacy_total(raw_lines, kind)
                )

    def test_invoice_fields_are_consistent(self):
        engine = PricingEngine()
        invoice = engine.price(
            [LineItem("A", 10, 2000)], "premium"
        )
        self.assertEqual(invoice.customer_kind, "premium")
        self.assertEqual(invoice.lines, (LineItem("A", 10, 2000),))
        self.assertEqual(invoice.subtotal_cents, 20000)
        self.assertEqual(invoice.discount_cents, 1000)
        self.assertEqual(invoice.tax_cents, 1900)
        self.assertEqual(invoice.total_cents, 20900)
        self.assertEqual(
            invoice.total_cents,
            invoice.subtotal_cents - invoice.discount_cents + invoice.tax_cents,
        )

    def test_empty_lines_give_an_all_zero_invoice(self):
        invoice = PricingEngine().price([], "standard")
        self.assertEqual(
            invoice,
            Invoice(
                customer_kind="standard",
                lines=(),
                subtotal_cents=0,
                discount_cents=0,
                tax_cents=0,
                total_cents=0,
            ),
        )

    def test_lines_may_be_a_generator_and_are_materialised_as_a_tuple(self):
        items = (LineItem("A", 1, 1000) for _ in range(1))
        invoice = PricingEngine().price(items, "standard")
        self.assertIsInstance(invoice.lines, tuple)
        self.assertEqual(invoice.total_cents, 1200)

    def test_unknown_kind_raises_like_legacy(self):
        engine = PricingEngine()
        with self.assertRaises(ValueError):
            engine.price([LineItem("A", 1, 100)], "wholesale")
        with self.assertRaises(ValueError):
            engine.price([], "wholesale")

    def test_injected_tax_policy_is_the_seam(self):
        class FlatTax:
            def tax_cents(self, customer_kind, taxable_cents):
                return 42

        engine = PricingEngine(tax_policy=FlatTax())
        invoice = engine.price([LineItem("A", 1, 1000)], "anything")
        self.assertEqual(invoice.tax_cents, 42)
        self.assertEqual(invoice.total_cents, 1042)

    def test_custom_discount_threshold_and_rate(self):
        # subtotal 2000 >= 1000 -> 10% discount = 200, taxable 1800,
        # standard tax 20% = 360 -> 2160
        engine = PricingEngine(
            discount_threshold_cents=1000, discount_rate=0.10
        )
        invoice = engine.price([LineItem("A", 1, 2000)], "standard")
        self.assertEqual(invoice.discount_cents, 200)
        self.assertEqual(invoice.tax_cents, 360)
        self.assertEqual(invoice.total_cents, 2160)
        # Below the custom threshold no discount applies.
        below = engine.price([LineItem("A", 1, 999)], "standard")
        self.assertEqual(below.discount_cents, 0)


class RecordingStore:
    def __init__(self, events):
        self.events = events
        self.saved = []

    def save(self, invoice):
        self.events.append("save")
        self.saved.append(invoice)


class RecordingNotifier:
    def __init__(self, events):
        self.events = events
        self.notified = []

    def notify(self, invoice):
        self.events.append("notify")
        self.notified.append(invoice)


class TestBillingService(unittest.TestCase):
    def test_bill_prices_saves_then_notifies_in_order(self):
        events = []
        store = RecordingStore(events)
        notifier = RecordingNotifier(events)
        service = BillingService(PricingEngine(), store, notifier)

        invoice = service.bill([LineItem("A", 2, 500)], "standard")

        self.assertEqual(events, ["save", "notify"])
        self.assertEqual(invoice.total_cents, 1200)
        self.assertEqual(store.saved, [invoice])
        self.assertEqual(notifier.notified, [invoice])

    def test_bill_without_a_notifier_still_saves_and_returns(self):
        store = InMemoryInvoiceStore()
        service = BillingService(PricingEngine(), store)
        invoice = service.bill([LineItem("A", 1, 10000)], "standard")
        self.assertEqual(invoice.total_cents, 11400)
        self.assertEqual(store.invoices, [invoice])

    def test_in_memory_store_accumulates_invoices(self):
        store = InMemoryInvoiceStore()
        service = BillingService(PricingEngine(), store)
        first = service.bill([LineItem("A", 1, 100)], "exempt")
        second = service.bill([LineItem("B", 1, 200)], "exempt")
        self.assertEqual(store.invoices, [first, second])

    def test_failed_pricing_saves_and_notifies_nothing(self):
        events = []
        store = RecordingStore(events)
        notifier = RecordingNotifier(events)
        service = BillingService(PricingEngine(), store, notifier)
        with self.assertRaises(ValueError):
            service.bill([LineItem("A", 1, 100)], "wholesale")
        self.assertEqual(events, [])
        self.assertEqual(store.saved, [])
        self.assertEqual(notifier.notified, [])


if __name__ == "__main__":
    unittest.main()
