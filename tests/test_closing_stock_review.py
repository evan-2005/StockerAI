from datetime import date, timedelta
from decimal import Decimal
import unittest

from backend.stock_review import StockReviewSimulator


DAY = date(2026, 12, 2)


def review_simulator(supplier, authorized_units=2, initial_stock=10):
    return StockReviewSimulator(
        sku="A", first_day=DAY, initial_stock=initial_stock, authorized_units=authorized_units,
        supplier=supplier, holding_cost_per_unit_day=Decimal("0.05"),
        order_fixed_cost=Decimal("3.00"))


class ClosingStockReviewTests(unittest.TestCase):
    def test_authorized_shortfall_arrives_before_the_next_days_sales(self):
        submissions = []

        def accept(day, sku, quantity):
            submissions.append((day, sku, quantity))
            return quantity

        simulator = review_simulator(accept)
        tonight = simulator.run_day(demand=6)
        self.assertEqual((tonight.units_sold, tonight.closing_stock, tonight.holding_cost),
                         (6, 4, Decimal("0.20")))
        self.assertEqual((tonight.decision.orderQty, tonight.decision.pauseListing), (2, False))
        self.assertEqual(submissions, [(DAY, "A", 2)])
        self.assertEqual((tonight.submitted_units, tonight.accepted_units, tonight.delivered_units,
                          tonight.restock_fee), (2, 2, 0, Decimal("3.00")))

        tomorrow = simulator.run_day(demand=6)
        self.assertEqual((tomorrow.day, tomorrow.delivered_units, tomorrow.units_sold,
                          tomorrow.closing_stock, tomorrow.holding_cost),
                         (DAY + timedelta(days=1), 2, 6, 0, 0))

    def test_purchase_above_permission_stays_a_proposal(self):
        def unexpected_submission(*args):
            self.fail(f"Sent an unauthorized order: {args}")

        simulator = review_simulator(unexpected_submission, authorized_units=1)
        tonight = simulator.run_day(demand=6)
        self.assertEqual(tonight.decision.orderQty, 2)
        self.assertIsNone(tonight.submitted_units)
        self.assertIsNone(tonight.accepted_units)
        self.assertEqual(tonight.restock_fee, 0)
        tomorrow = simulator.run_day(demand=6)
        self.assertEqual((tomorrow.delivered_units, tomorrow.units_sold), (0, 4))

    def test_only_supplier_accepted_units_arrive_and_incur_a_fee(self):
        for accepted, fee, sales in ((0, 0, 4), (1, 3, 5)):
            with self.subTest(accepted=accepted):
                simulator = review_simulator(lambda day, sku, quantity: accepted)
                tonight = simulator.run_day(demand=6)
                self.assertEqual((tonight.submitted_units, tonight.accepted_units,
                                  tonight.restock_fee), (2, accepted, fee))
                tomorrow = simulator.run_day(demand=6)
                self.assertEqual((tomorrow.delivered_units, tomorrow.units_sold,
                                  tomorrow.restock_fee), (accepted, sales, 0))

    def test_close_pause_applies_after_todays_sales(self):
        simulator = review_simulator(lambda day, sku, quantity: 0)
        tonight = simulator.run_day(demand=6, stock_cancellation=True)
        self.assertEqual(tonight.units_sold, 6)
        self.assertTrue(tonight.decision.pauseListing)

        tomorrow = simulator.run_day(demand=3)
        self.assertEqual((tomorrow.units_sold, tomorrow.closing_stock), (0, 4))
        self.assertTrue(tomorrow.decision.pauseListing)

    def test_morning_receipt_reopens_a_paused_listing_before_buyers_arrive(self):
        for demand, closing_stock, holding_cost, next_order in (
            (6, 0, Decimal("0"), 6),
            (2, 4, Decimal("0.20"), 0),
        ):
            with self.subTest(demand=demand):
                simulator = review_simulator(lambda day, sku, quantity: quantity, authorized_units=6, initial_stock=16)
                simulator.run_day(demand=6)  # Fully available evidence before the cancellation.
                tonight = simulator.run_day(demand=6, stock_cancellation=True)
                self.assertTrue(tonight.decision.pauseListing)
                self.assertTrue(tonight.decision.unknown_sellable_stock)
                self.assertIsNone(tonight.accepted_units)
                waiting = simulator.run_day(demand=0)
                self.assertTrue(waiting.decision.unknown_sellable_stock)
                self.assertIsNone(waiting.accepted_units)
                counted = simulator.run_day(demand=0, confirmed_sellable_units=0)
                self.assertTrue(counted.decision.pauseListing)
                self.assertEqual((counted.closing_stock, counted.accepted_units), (0, 6))

                tomorrow = simulator.run_day(demand=demand)
                self.assertEqual((tomorrow.delivered_units, tomorrow.units_sold), (6, demand))
                self.assertEqual((tomorrow.closing_stock, tomorrow.holding_cost),
                                 (closing_stock, holding_cost))
                self.assertEqual((tomorrow.decision.orderQty, tomorrow.decision.pauseListing),
                                 (next_order, False))

    def test_supplier_cannot_book_more_than_the_authorized_submission(self):
        replies = iter([3, 2])
        simulator = review_simulator(lambda day, sku, quantity: next(replies))
        with self.assertRaisesRegex(ValueError, "accepted units"):
            simulator.run_day(demand=6)

        tonight = simulator.run_day(demand=6)
        self.assertEqual((tonight.day, tonight.closing_stock, tonight.accepted_units),
                         (DAY, 4, 2))
