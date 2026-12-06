import json
import unittest

from fastapi.testclient import TestClient

from backend.main import app
from backend.scoring import EXAMPLE


class SingleRunScoreTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.run_data = json.loads(EXAMPLE.read_bytes())

    def score(self):
        response = self.client.post("/api/evaluation/score", json=self.run_data)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_example_through_both_endpoints(self):
        score = self.score()
        self.assertEqual(self.client.get("/api/evaluation/example").json(), score)
        self.assertEqual([score[k] for k in ("order_cost", "holding_cost", "lost_margin",
                                             "total_cost", "downtime_minutes")], [20, 2, 40, 62, 120])
        self.assertFalse(score["partial_costs"])
        self.assertEqual([w["status"] for w in score["windows"][:6]], ["Awaiting full window"] * 6)
        first, second = score["windows"][-2:]
        self.assertEqual((first["orders"], first["non_fulfilled"], first["nfr"]), (10, 1, 0.1))
        self.assertEqual((second["orders"], second["non_fulfilled"], second["nfr"]), (10, 0, 0))
        self.assertEqual(score["status"], "Breach")
        self.assertEqual(score["peak"], {"points": 1, "ending": "2026-06-07"})

    def test_exact_thresholds_and_counts(self):
        for d in self.run_data["days"]:
            d.update(total_orders=0, non_fulfilled_orders=0)
        for failed, total, points in [(29, 291, 0), (29, 290, 1), (30, 301, 0), (30, 300, 2),
                                      (29, 146, 1), (29, 145, 3), (30, 151, 2), (30, 150, 4)]:
            with self.subTest(failed=failed, total=total):
                self.run_data["days"][3].update(total_orders=total, non_fulfilled_orders=failed)
                score = self.score()
                self.assertEqual([w["points"] for w in score["windows"][-2:]], [points, points])
                self.assertEqual(score["peak"], {"points": points, "ending": "2026-06-07"})
                self.assertEqual(score["status"], "Breach" if points else "Eligible")

    def test_no_orders_is_different_from_zero_failures(self):
        for d in self.run_data["days"]:
            d.update(total_orders=0, non_fulfilled_orders=0)
        score = self.score()
        self.assertEqual(score["status"], "Eligible")
        self.assertIsNone(score["peak"])
        self.assertEqual(score["total_cost"], 62)
        self.assertEqual(score["windows"][-1]["status"], "N/A — no orders")
        self.assertIsNone(score["windows"][-1]["nfr"])
        self.run_data["days"][-1]["total_orders"] = 4
        self.assertEqual(self.score()["windows"][-1]["nfr"], 0)

    def test_missing_date_and_missing_counts(self):
        self.run_data["days"].pop(0)
        del self.run_data["days"][-1]["total_orders"]
        self.run_data["days"].reverse()
        score = self.score()
        self.assertEqual((score["arm"], score["status"]), ("context", "Incomplete"))
        self.assertEqual(score["missing_dates"], ["2026-06-01", "2026-06-08"])
        self.assertNotIn("2026-06-01", score["daily_orders"])
        self.assertEqual(score["daily_orders"]["2026-06-08"], {"total_orders": None, "non_fulfilled_orders": 0})
        self.assertEqual(score["daily_orders"]["2026-06-02"], {"total_orders": 2, "non_fulfilled_orders": 0})
        self.assertTrue(score["partial_costs"])
        self.assertIsNone(score["downtime_minutes"])
        self.assertEqual(score["windows"][-1]["status"], "Incomplete")
        self.assertIsNone(score["windows"][-1]["nfr"])

    def test_registered_horizon_detects_truncated_trace(self):
        for scenario in ("S1-clean-steady", "S3-campaign-transfer", "S5-regime-break"):
            with self.subTest(scenario=scenario):
                self.run_data["scenario_id"] = scenario
                score = self.score()
                self.assertEqual(score["status"], "Incomplete")
                self.assertEqual(score["missing_dates"][-1], "2026-12-04")

    def test_malformed_counts_dates_and_skus(self):
        base = self.run_data["days"][0]
        for override in ({"total_orders": 0}, {"restock_orders": -1}, {"total_orders": 1.5},
                         {"date": "2026-06-02"}, {"date": "2026-07-01"}, {"lost_units_by_sku": {"X": 1}}):
            with self.subTest(override=override):
                self.run_data["days"][0] = base | override
                response = self.client.post("/api/evaluation/score", json=self.run_data)
                self.assertEqual(response.status_code, 422)
