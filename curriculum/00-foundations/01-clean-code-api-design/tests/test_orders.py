import unittest
from dataclasses import FrozenInstanceError

from orders import (
    CustomerTier,
    InsufficientStock,
    LineItem,
    Order,
    OrderError,
    OrderService,
    PaymentDeclined,
    PremiumDiscount,
    Receipt,
    StandardDiscount,
)


class FakeInventory:
    """Recording fake: appends to a shared event log so tests can assert ordering."""

    def __init__(self, events, fail_skus=()):
        self.events = events
        self.reserved = []
        self._fail_skus = set(fail_skus)

    def reserve(self, sku, quantity):
        self.events.append(("reserve", sku, quantity))
        if sku in self._fail_skus:
            raise InsufficientStock(f"out of stock: {sku}")
        self.reserved.append((sku, quantity))


class FakePayments:
    """Recording fake gateway; declines the token 'declined'."""

    def __init__(self, events):
        self.events = events
        self.charges = []

    def charge(self, amount_cents, payment_token):
        self.events.append(("charge", amount_cents, payment_token))
        self.charges.append((amount_cents, payment_token))
        if payment_token == "declined":
            raise PaymentDeclined("card declined")
        return "pay_test_123"


def _order(tier=CustomerTier.STANDARD, items=None):
    if items is None:
        items = (
            LineItem(sku="sku-a", quantity=2, unit_price_cents=500),  # 1000
            LineItem(sku="sku-b", quantity=1, unit_price_cents=250),  #  250
        )
    return Order(
        order_id="order-1",
        customer_id="cust-1",
        tier=tier,
        items=items,
    )


class TestLineItem(unittest.TestCase):
    def test_line_total_math(self):
        self.assertEqual(
            LineItem(sku="sku-a", quantity=3, unit_price_cents=199).line_total_cents,
            597,
        )
        # A zero price is valid (e.g. a free item).
        self.assertEqual(
            LineItem(sku="free", quantity=1, unit_price_cents=0).line_total_cents, 0
        )

    def test_validation_errors(self):
        for bad_sku in ("", "   "):
            with self.assertRaises(OrderError):
                LineItem(sku=bad_sku, quantity=1, unit_price_cents=100)
        for bad_qty in (0, -1):
            with self.assertRaises(OrderError):
                LineItem(sku="sku-a", quantity=bad_qty, unit_price_cents=100)
        with self.assertRaises(OrderError):
            LineItem(sku="sku-a", quantity=1, unit_price_cents=-1)

    def test_frozen(self):
        item = LineItem(sku="sku-a", quantity=1, unit_price_cents=100)
        with self.assertRaises(FrozenInstanceError):
            item.quantity = 5


class TestOrder(unittest.TestCase):
    def test_validation_errors(self):
        good_items = (LineItem(sku="sku-a", quantity=1, unit_price_cents=100),)
        with self.assertRaises(OrderError):
            Order(order_id="", customer_id="c1", tier=CustomerTier.STANDARD, items=good_items)
        with self.assertRaises(OrderError):
            Order(order_id="  ", customer_id="c1", tier=CustomerTier.STANDARD, items=good_items)
        with self.assertRaises(OrderError):
            Order(order_id="o1", customer_id="", tier=CustomerTier.STANDARD, items=good_items)
        with self.assertRaises(OrderError):
            Order(order_id="o1", customer_id="   ", tier=CustomerTier.STANDARD, items=good_items)
        with self.assertRaises(OrderError):
            Order(order_id="o1", customer_id="c1", tier=CustomerTier.STANDARD, items=())

    def test_frozen(self):
        order = _order()
        with self.assertRaises(FrozenInstanceError):
            order.order_id = "other"

    def test_subtotal_and_default_total(self):
        order = _order()  # subtotal 1000 + 250
        self.assertEqual(order.subtotal_cents, 1250)
        # Default policy is StandardDiscount: no discount.
        self.assertEqual(order.total_cents(), 1250)
        self.assertEqual(order.total_cents(None), 1250)
        self.assertEqual(order.total_cents(StandardDiscount()), 1250)

    def test_premium_discount_ten_percent_floor(self):
        self.assertEqual(
            PremiumDiscount().discount_cents(1000, CustomerTier.PREMIUM), 100
        )
        # Floor via integer division: 10% of 999 is 99 (not 100, not 99.9).
        self.assertEqual(
            PremiumDiscount().discount_cents(999, CustomerTier.PREMIUM), 99
        )
        self.assertEqual(
            StandardDiscount().discount_cents(999, CustomerTier.PREMIUM), 0
        )

        order = _order(
            tier=CustomerTier.PREMIUM,
            items=(LineItem(sku="sku-x", quantity=1, unit_price_cents=999),),
        )
        self.assertEqual(order.subtotal_cents, 999)
        self.assertEqual(order.total_cents(PremiumDiscount()), 900)
        self.assertEqual(order.total_cents(), 999)

    def test_create_converts_iterable_to_tuple(self):
        items = [
            LineItem(sku="sku-a", quantity=1, unit_price_cents=100),
            LineItem(sku="sku-b", quantity=2, unit_price_cents=50),
        ]
        order = Order.create(
            "order-9", "cust-9", CustomerTier.PREMIUM, (i for i in items)
        )
        self.assertIsInstance(order.items, tuple)
        self.assertEqual(order.items, tuple(items))
        self.assertEqual(order.order_id, "order-9")
        self.assertEqual(order.subtotal_cents, 200)

        with self.assertRaises(OrderError):
            Order.create("order-9", "cust-9", CustomerTier.STANDARD, [])


class TestOrderService(unittest.TestCase):
    def test_happy_path_reserves_before_charging(self):
        events = []
        inventory = FakeInventory(events)
        payments = FakePayments(events)
        service = OrderService(
            inventory, payments, discount_policy=PremiumDiscount()
        )
        order = _order(tier=CustomerTier.PREMIUM)  # subtotal 1250, 10% off = 1125

        receipt = service.place_order(order, payment_token="tok_good")

        self.assertEqual(
            receipt,
            Receipt(
                order_id="order-1",
                amount_cents=1125,
                payment_ref="pay_test_123",
                status="paid",
            ),
        )
        # Every line is reserved BEFORE the single charge, with the discounted amount.
        self.assertEqual(
            events,
            [
                ("reserve", "sku-a", 2),
                ("reserve", "sku-b", 1),
                ("charge", 1125, "tok_good"),
            ],
        )
        self.assertEqual(inventory.reserved, [("sku-a", 2), ("sku-b", 1)])
        self.assertEqual(payments.charges, [(1125, "tok_good")])

    def test_default_policy_charges_full_subtotal(self):
        events = []
        service = OrderService(FakeInventory(events), FakePayments(events))
        receipt = service.place_order(_order(), payment_token="tok_good")
        self.assertEqual(receipt.amount_cents, 1250)
        self.assertEqual(receipt.status, "paid")

    def test_insufficient_stock_skips_charge(self):
        events = []
        inventory = FakeInventory(events, fail_skus={"sku-b"})
        payments = FakePayments(events)
        service = OrderService(inventory, payments)

        with self.assertRaises(InsufficientStock):
            service.place_order(_order(), payment_token="tok_good")

        self.assertEqual(payments.charges, [])
        self.assertNotIn("charge", [e[0] for e in events])
        # Reservations were attempted in line order before the failure.
        self.assertEqual(
            events, [("reserve", "sku-a", 2), ("reserve", "sku-b", 1)]
        )

    def test_declined_payment_propagates(self):
        events = []
        service = OrderService(FakeInventory(events), FakePayments(events))

        with self.assertRaises(PaymentDeclined):
            service.place_order(_order(), payment_token="declined")

        # Stock was reserved first, then the charge was attempted and declined.
        self.assertEqual(
            events,
            [
                ("reserve", "sku-a", 2),
                ("reserve", "sku-b", 1),
                ("charge", 1250, "declined"),
            ],
        )

    def test_empty_payment_token_rejected_before_any_side_effect(self):
        events = []
        inventory = FakeInventory(events)
        payments = FakePayments(events)
        service = OrderService(inventory, payments)

        for bad_token in ("", "   "):
            with self.assertRaises(OrderError):
                service.place_order(_order(), payment_token=bad_token)

        self.assertEqual(events, [])
        self.assertEqual(inventory.reserved, [])
        self.assertEqual(payments.charges, [])


class TestReceiptAndErrors(unittest.TestCase):
    def test_receipt_defaults_to_paid_and_is_frozen(self):
        receipt = Receipt(order_id="o1", amount_cents=100, payment_ref="pay_1")
        self.assertEqual(receipt.status, "paid")
        with self.assertRaises(FrozenInstanceError):
            receipt.status = "refunded"

    def test_error_hierarchy(self):
        self.assertTrue(issubclass(OrderError, ValueError))
        self.assertTrue(issubclass(InsufficientStock, Exception))
        self.assertTrue(issubclass(PaymentDeclined, Exception))


if __name__ == "__main__":
    unittest.main()
