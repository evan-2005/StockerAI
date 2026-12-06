import json
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from backend.main import app
from backend.restock_terms import RestockTerms
from backend.supplier_week import PATTERNS, agent_week, recorded_week


class SupplierWeekTests(unittest.TestCase):
    def test_bundled_month_matches_both_policies_and_the_day_six_replay(self):
        asset = Path(__file__).resolve().parents[1] / "frontend/src/supplierWeek.json"
        presets = json.loads(asset.read_text())
        self.assertEqual([p["id"] for p in presets], [key for key, _, _ in PATTERNS])
        for preset, (_, name, arrivals) in zip(presets, PATTERNS, strict=True):
            self.assertEqual(preset["name"], name)
            self.assertEqual(preset["week"], recorded_week(arrivals))
            self.assertEqual(len(arrivals), 30)
            for arm in ("fixed", "agent"):
                self.assertEqual([d["date"] for d in preset["week"][arm]],
                                 [f"2026-12-{day:02d}" for day in range(1, 31)])
        week = presets[0]["week"]
        fixed, agent = week["fixed"], week["agent"]
        self.assertEqual(week["judgeDemand"], [30] * 30)
        self.assertEqual(week["priorReviews"], 2)
        self.assertEqual(week["safetyStockUnits"], 2)
        self.assertEqual([d["ordered"] for d in fixed], [0, 0] + [25] * 28)
        self.assertEqual([d["ordered"] for d in agent], [0, 0, 22] + [30] * 27)
        dates = [d["date"] for d in agent]
        for i, day in enumerate(agent):
            self.assertEqual(day["recentDates"], dates[max(0, i - 2):i + 1])
        self.assertIsNone(agent[1]["record"])
        record = agent[2]["record"]
        self.assertEqual(record["written"], dates[2])
        self.assertEqual(record["sales"], [{"date": d, "sold": 30} for d in dates[:3]])
        self.assertEqual(agent[5]["record"], record)
        self.assertTrue(all(day["closing"] == 2 for day in agent[3:]))
        replay = week["memoryReplay"]
        self.assertEqual((replay["date"], replay["record"]), (dates[5], record["ref"]))
        self.assertEqual(replay["with_record"], {"ordered": agent[5]["ordered"], "nextDayServed": agent[6]["sold"]})
        self.assertEqual(replay["without_record"], replay["with_record"])
        for frames, served, profit in ((fixed, 775, "3784.75"), (agent, 900, "4407.30")):
            self.assertTrue(all(day["nfr"] is None for day in frames[:6]))
            for i in range(6, 30):
                self.assertEqual(frames[i]["orders"], sum(d["sold"] for d in frames[i-6:i+1]))
                self.assertEqual(frames[i]["nfr"], 0)
            final = frames[-1]
            self.assertEqual((final["served"], final["profit"]), (served, profit))

    def test_custom_arrivals_drive_both_policies_and_financial_results(self):
        arrivals = [0, 9, 12, 67, 14, 42, 20] * 4 + [7, 93]
        response = TestClient(app).post("/api/simulation/week", json={"buyers": arrivals})
        self.assertEqual(response.status_code, 200)
        week = response.json()
        self.assertEqual(week["judgeDemand"], arrivals)
        self.assertNotIn("control", week)
        for arm in ("fixed", "agent"):
            opening = week["initialStock"]
            lost = served = 0
            for buyers, day in zip(arrivals, week[arm], strict=True):
                sold = min(opening, buyers)
                self.assertEqual((day["sold"], day["closing"]), (sold, opening - sold))
                if arm == "fixed":
                    self.assertEqual(day["ordered"], 25 if day["closing"] <= 10 else 0)
                else:
                    self.assertEqual(day["proposed"], day["ordered"])
                opening = day["closing"] + day["ordered"]
                lost += 5 * (buyers - sold)
                served += sold
                self.assertEqual(day["served"], served)
                self.assertEqual(float(day["lost"]), lost)

    def test_rising_demand_sellouts_raise_the_order_above_units_sold(self):
        days, _ = agent_week([12, 18, 24, 30, 36, 42, 48])
        self.assertEqual((days[4]["sold"], days[4]["closingEstimate"]), (23, 21))
        for day in days[4:6]:
            self.assertEqual(day["observationType"], "lower_bound")
            self.assertGreater(day["ordered"], day["sold"])
            self.assertEqual(day["ordered"], day["selloutTarget"])
        self.assertGreater(days[5]["sold"], days[4]["sold"])
        unseen_surge, _ = agent_week([12, 18, 24, 30, 360, 420, 480])
        self.assertEqual(days, unseen_surge)

    def test_agent_learns_to_order_before_recurring_sellouts(self):
        for period in (3, 7):
            arrivals = [90 if i % period == period // 2 else 20 for i in range(30)]
            days, _ = agent_week(arrivals)
            peaks = [i for i, buyers in enumerate(arrivals) if buyers == 90]
            with self.subTest(period=period):
                self.assertGreater(days[peaks[-1]]["sold"], days[peaks[1]]["sold"])
                before = days[peaks[-1] - 1]
                forecast = before["forecast"]
                self.assertEqual(forecast["period"], period)
                self.assertGreater(forecast["gain"], 0)
                self.assertTrue(all(row["day"] <= before["date"] for row in forecast["evidence"]))
                self.assertEqual(before["requested"], forecast["target"] - before["closing"])
                self.assertLess(days[peaks[-1]]["ordered"], before["ordered"])

    def test_forecasts_change_with_visible_evidence(self):
        rising, _ = agent_week([12 + i * 2 for i in range(24)])
        self.assertEqual(rising[-1]["forecast"]["method"], "trend")
        self.assertEqual(rising[-1]["forecast"]["target"], 62)
        spike = [90 if i % 7 == 3 else 20 for i in range(30)]
        days, _ = agent_week(spike)
        # Both peak sizes exceed warehouse capacity, so sales can never distinguish them.
        hidden, _ = agent_week([900 if buyers == 90 else buyers for buyers in spike])
        larger, _ = agent_week([9000 if buyers == 90 else buyers for buyers in spike])
        self.assertEqual(hidden, larger)
        stopped, _ = agent_week(spike[:18] + [20] * 12)
        self.assertEqual(days[:18], stopped[:18])
        self.assertIsNone(stopped[-1]["forecast"])
        isolated, _ = agent_week(spike[:4] + [20] * 26)
        self.assertTrue(all(day["forecast"] is None for day in isolated))

    def test_sellouts_raise_stock_until_an_in_stock_day_reveals_demand(self):
        days = recorded_week([150] * 7, RestockTerms(opening_cash=5000, capacity=300))["agent"]
        self.assertEqual(days[0]["sold"], 100)
        for day in days:
            if day["observationType"] == "exact":
                break
            self.assertIsNone(day["closingEstimate"])
            self.assertIsNone(day["record"])
            self.assertGreater(day["ordered"], day["sold"])
        self.assertEqual(days[-1]["closingEstimate"], 150)
        self.assertEqual((days[-1]["sold"], days[-1]["closing"], days[-1]["ordered"]), (150, 2, 150))

    def test_orders_use_settled_cash_and_available_slots_for_the_selected_sku(self):
        terms = {"sku": "C", "opening_cash": "94.00", "capacity": 40, "minimum_order": 5}
        response = TestClient(app).post("/api/simulation/week", json={"buyers": [300] * 30, "terms": terms})
        self.assertEqual(response.status_code, 200)
        week = response.json()
        self.assertEqual(week["initialStock"], 10)
        self.assertEqual((week["terms"]["unit_cost"], week["terms"]["space_per_unit"]), ("30", 4))
        for arm in ("fixed", "agent"):
            cash = 94
            for day in week[arm]:
                qty = day["ordered"]
                payment = qty * 30 + (3 if qty else 0)
                self.assertLessEqual(payment, cash)
                self.assertLessEqual((qty + day["closing"]) * 4, 40)
                self.assertTrue(qty == 0 or qty >= 5)
                cash += day["sold"] * 35 - payment
            self.assertEqual([d["ordered"] for d in week[arm][:2]], [0, 10])
        first, second = week["agent"][:2]
        self.assertIn("cash", first["decisionReason"])
        self.assertIn("minimum order", first["decisionReason"])
        self.assertIn("storage space", second["decisionReason"])

    def test_smaller_forecast_order_buys_profitable_minimum(self):
        days, _ = agent_week([12, 18, 24, 30], RestockTerms(minimum_order=12))
        self.assertEqual((days[3]["requested"], days[3]["ordered"]), (7, 12))
        self.assertEqual(days[3]["decisionReason"], "buy disclosed minimum")

    def test_future_spike_is_visible_only_to_the_viewer(self):
        steady = recorded_week([20] * 7)
        spike = recorded_week([20, 20, 20, 90, 20, 20, 20])
        self.assertEqual(steady["agent"][:3], spike["agent"][:3])
        self.assertEqual(steady["fixed"][:3], spike["fixed"][:3])
        for arm in ("fixed", "agent"):
            self.assertEqual(spike[arm][3]["sold"], 40)
        self.assertEqual(spike["judgeDemand"][3], 90)

    def test_week_of_zero_demand_is_valid_and_costs_money_to_hold(self):
        week = recorded_week([0] * 7)
        for arm in ("fixed", "agent"):
            self.assertEqual(week[arm][-1]["profit"], "-35.00")
            self.assertEqual(week[arm][-1]["served"], 0)

    def test_custom_pattern_requires_thirty_nonnegative_whole_counts(self):
        client = TestClient(app)
        for buyers in ([1] * 7, [1] * 29, [1] * 31, [0] * 29 + [-1], [0] * 29 + [2.5], [True] * 30):
            with self.subTest(buyers=buyers):
                self.assertEqual(client.post("/api/simulation/week", json={"buyers": buyers}).status_code, 422)
