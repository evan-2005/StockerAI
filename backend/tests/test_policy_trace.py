import unittest

from backend.policy_trace import policy_trace


class PolicyTraceTests(unittest.TestCase):
    def test_decisions_reproduce_the_recorded_run(self):
        days = policy_trace()["days"]
        self.assertEqual(len(days), 187)
        self.assertEqual(sum(len(d["decisions"]) for d in days), 561)
        opening = days[0]["decisions"]["C"]
        self.assertEqual((opening["question"], opening["proposal"], opening["samples"]), ("lead_time", 0, 0))
        self.assertEqual(days[1]["decisions"]["C"]["question"], "supplier_cap")
        campaign = next(d for d in days if d["date"] == "2026-12-02")["decisions"]["C"]
        self.assertEqual((campaign["inbound"], campaign["samples"], campaign["lift"]), (38, 14, 8))
        self.assertEqual((campaign["proposal"], campaign["accepted"]), (2, 2))

    def test_chart_evidence_matches_policy_observation_window(self):
        days = policy_trace()["days"]
        for i, day in enumerate(days):
            for sku, entry in day["decisions"].items():
                samples = [d["decisions"][sku]["sold"] for d in days[max(0, i - 14):i] if d["decisions"][sku]["eligible"]]
                self.assertEqual(len(samples), entry["samples"])
                if samples:
                    self.assertAlmostEqual(sum(samples)/len(samples), entry["mean"])
                else:
                    self.assertIsNone(entry["mean"])
