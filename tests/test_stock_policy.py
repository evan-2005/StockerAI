from dataclasses import replace
from datetime import date, timedelta
from fractions import Fraction
import unittest

from estimator import SalesDay, estimate, learn_campaign_lift
from policy import StockState, decide


DAY = date(2026, 12, 2)
ONE_DAY = timedelta(days=1)
REPLIES = {"lead_time": 10, "supplier_cap": 40}


class StockPolicyTests(unittest.TestCase):
    def test_available_zero_stockout_zero_and_midday_sellout(self):
        prior = SalesDay(DAY - 2 * ONE_DAY, 4, True)
        for units, available, mean, bounds, count in [
            (0, True, 2, (0, 4), 2),
            (0, False, 4, None, 1),
            (5, False, 4, None, 1),
        ]:
            with self.subTest(units=units, available=available):
                history = [prior, SalesDay(DAY - ONE_DAY, units, available)]
                result = estimate(history, DAY, ())
                self.assertEqual((result.daily_mean, result.observed_range, result.sample_count),
                                 (mean, bounds, count))

    def test_window_uses_only_completed_eligible_days(self):
        campaign = DAY - 3 * ONE_DAY
        history = [
            SalesDay(DAY - 15 * ONE_DAY, 30, True),
            SalesDay(DAY - 14 * ONE_DAY, 2, True),
            SalesDay(DAY - ONE_DAY, 50, True, reliable=False),
            SalesDay(campaign, 90, True),
            SalesDay(DAY, 77, True),
        ]
        self.assertEqual(estimate(history, DAY, {campaign}).daily_mean, 2)

    def test_cold_start_and_genuine_zero(self):
        history = [SalesDay(DAY - i * ONE_DAY, 0, False) for i in range(1, 15)]
        unavailable = decide(DAY, history, (), StockState(0), REPLIES)
        self.assertEqual((unavailable.orderQty, unavailable.reason), (0, "insufficient demand evidence"))
        eligible = [replace(obs, available_all_day=True) for obs in history]
        self.assertEqual(estimate(eligible, DAY, ()).daily_mean, 0)
        self.assertEqual(decide(DAY, eligible, (), StockState(0), REPLIES).reason, "lead-time coverage")

    def test_disclosure_and_unknown_replies(self):
        history = [SalesDay(DAY - ONE_DAY, 6, True)]
        stock = StockState(0)
        for replies, question, quantity in [
            ({}, "lead_time", 0),
            ({"lead_time": 10}, "supplier_cap", 0),
            (REPLIES, None, 40),
            ({"lead_time": 10, "supplier_cap": None}, None, 60),
            ({"lead_time": None, "supplier_cap": 40}, None, 0),
        ]:
            with self.subTest(replies=replies):
                result = decide(DAY, history, (), stock, replies)
                self.assertEqual((result.question, result.orderQty), (question, quantity))
                self.assertEqual(result.unchecked_cap, "supplier_cap" in replies and replies["supplier_cap"] is None)

    def test_damage_late_delivery_and_confirmed_recovery(self):
        due = DAY + 10 * ONE_DAY
        damaged = StockState(5, stock_cancellation=True, confirmed_inbound=((due, 10),))
        self.assertTrue(decide(DAY, [], (), damaged, {}).pauseListing)
        self.assertFalse(decide(DAY, [], (), replace(damaged, listing_stock=0), {}).pauseListing)
        timely = replace(damaged, confirmed_inbound=((DAY, 10),))
        self.assertFalse(decide(DAY, [], (), timely, {}).pauseListing)
        paused = replace(damaged, listing_paused=True)
        self.assertTrue(decide(due, [], (), paused, {}).pauseListing)
        received = replace(paused, listing_stock=10, confirmed_inbound=(), sellable_stock_confirmed=True)
        self.assertFalse(decide(due, [], (), received, {}).pauseListing)

    def test_cancellation_through_stock_count_restock_and_reopening(self):
        history = [SalesDay(DAY - ONE_DAY, 3, True)]
        replies = {"lead_time": 2, "supplier_cap": 40}
        damaged = StockState(30, stock_cancellation=True)
        decision = decide(DAY, history, (), damaged, replies)
        self.assertTrue(decision.pauseListing)
        self.assertTrue(decision.unknown_sellable_stock)
        self.assertEqual((decision.orderQty, decision.reason), (0, "unknown sellable stock"))

        counted = replace(damaged, listing_paused=decision.pauseListing, confirmed_sellable_units=0)
        order_day = DAY + ONE_DAY
        order = decide(order_day, history, (), counted, replies)
        self.assertTrue(order.pauseListing)
        self.assertFalse(order.unknown_sellable_stock)
        self.assertEqual(order.orderQty, 6)

        due = order_day + 2 * ONE_DAY
        waiting = replace(counted, confirmed_inbound=((due, order.orderQty),))
        repeat = decide(order_day, history, (), waiting, replies)
        self.assertEqual(repeat.orderQty, 0)
        self.assertTrue(decide(due, history, (), waiting, replies).pauseListing)

        received = replace(waiting, confirmed_inbound=(), confirmed_sellable_units=order.orderQty)
        reopened = decide(due, history, (), received, replies)
        self.assertFalse(reopened.pauseListing)
        self.assertFalse(reopened.unknown_sellable_stock)
        self.assertEqual(reopened.orderQty, 6)

    def test_positive_correction_uses_exact_count_for_restock(self):
        history = [SalesDay(DAY - ONE_DAY, 3, True)]
        corrected = StockState(30, listing_paused=True, confirmed_sellable_units=8)
        result = decide(DAY, history, (), corrected, {"lead_time": 2, "supplier_cap": 40})
        self.assertFalse(result.pauseListing)
        self.assertEqual(result.orderQty, 4)

    def test_campaign_lift_survives_censored_campaign(self):
        sep, nov, dec = [date(2026, m, m) for m in (9, 11, 12)]
        campaigns = {sep, nov, dec}
        history = [SalesDay(sep - ONE_DAY, 2, True), SalesDay(sep, 18, True),
                   SalesDay(nov, 0, False), SalesDay(DAY - ONE_DAY, 2, True)]
        self.assertEqual(learn_campaign_lift(history, DAY, campaigns), 9)
        result = decide(DAY, history, campaigns, StockState(0), REPLIES)
        self.assertEqual(result.orderQty, 36)  # 18 on arrival day plus nine days at 2.
        self.assertFalse(result.unknown_campaign_lift)
        history[0] = replace(history[0], units_sold=0)
        unknown = decide(DAY, history, campaigns, StockState(0), REPLIES)
        self.assertEqual(unknown.orderQty, 20)
        self.assertTrue(unknown.unknown_campaign_lift)

    def test_confirmed_inbound_prevents_repeat_order(self):
        history = [SalesDay(DAY - ONE_DAY, 3, True)]
        stock = StockState(38)
        self.assertEqual(decide(DAY, history, (), stock, REPLIES).orderQty, 22)
        confirmed = replace(stock, confirmed_inbound=((DAY + 10 * ONE_DAY, 22),))
        self.assertEqual(decide(DAY, history, (), confirmed, REPLIES).orderQty, 0)

    def test_shared_estimate_accepts_an_explicit_campaign_lift(self):
        ordinary = estimate([SalesDay(DAY - ONE_DAY, 2, True)], DAY, ())
        self.assertEqual(ordinary.expected_units(campaign=True, lift=Fraction(9)), 18)
        self.assertEqual(ordinary.expected_units(campaign=False, lift=Fraction(9)), 2)
        self.assertEqual(ordinary.expected_units(campaign=True, lift=None), 2)

    def test_late_receipt_cannot_cover_earlier_shortfall(self):
        history = [SalesDay(DAY - ONE_DAY, 3, True)]
        stock = StockState(0, confirmed_inbound=((DAY + 12 * ONE_DAY, 30),))
        self.assertEqual(decide(DAY, history, (), stock, REPLIES).orderQty, 6)

    def test_fractional_demand_rounds_only_the_final_shortfall(self):
        history = [SalesDay(DAY - i * ONE_DAY, units, True) for i, units in enumerate((0, 2, 2), 1)]
        self.assertEqual(estimate(history, DAY, ()).daily_mean, Fraction(4, 3))
        self.assertEqual(decide(DAY, history, (), StockState(0), REPLIES).orderQty, 14)
