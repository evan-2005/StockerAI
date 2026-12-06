import unittest
from datetime import date, timedelta

from backend.adaptive_demand import AdaptiveDemand
from backend.supplier_week import agent_week


class PatternDiscoveryTests(unittest.TestCase):
    def test_long_cycle_is_proposed_from_sales_then_scored_on_later_days(self):
        arrivals = [60 if i % 10 == 2 else 12 for i in range(30)]
        days, _ = agent_week(arrivals)
        trials = [d["patternTrial"] for d in days if d.get("patternTrial")]
        self.assertTrue(any(t["period"] == 10 and t["checks"] == 0 for t in trials))
        before_peak = days[21]
        rule = before_peak["forecast"]
        self.assertEqual(rule["period"], 10)
        self.assertLess(rule["proposedOn"], rule["firstChecked"])
        self.assertLessEqual(rule["lastChecked"], before_peak["date"])
        self.assertEqual(rule["gain"], rule["usualError"] - rule["patternError"])
        self.assertGreater(days[22]["sold"], days[12]["sold"])

    def test_tie_keeps_jordan_and_only_observable_errors_count(self):
        agent = AdaptiveDemand()
        for i in range(1, 9):
            kind = {5: "unknown", 6: "lower_bound"}.get(i, "exact")
            sold = {5: 0, 6: 9}.get(i, 2 * i)
            # Both estimates exceed the sellout on day six.
            usual = 30 if i == 5 else 2 * (i + 1)
            trial = agent.review({"day": f"2026-12-{i:02}", "demand_type": kind, "units_sold": sold}, usual, 25)
        self.assertFalse(trial["adopted"])
        self.assertEqual((trial["patternError"], trial["usualError"]), (0, 0))
        self.assertEqual([c["day"] for c in trial["comparisons"]], [f"2026-12-{i:02}" for i in (4, 6, 7, 8)])
        sellout = trial["comparisons"][1]
        self.assertEqual((sellout["exact"], sellout["sold"], sellout["usual"], sellout["pattern"]), (False, 9, 30, 12))

    def test_learns_conditional_rule_at_irregular_intervals_and_compares_same_dates(self):
        agent = AdaptiveDemand()
        # 13 alone has two possible successors. The preceding sales distinguish them.
        series = []
        for gap in [1, 3, 2, 4, 1, 5, 2, 3, 1, 6]:
            series += [4] * gap + [9, 13, 3, 8, 13, 17]
        adopted = []
        for i, units in enumerate(series):
            day = (date(2026, 1, 1) + timedelta(days=i)).isoformat()
            trial = agent.review({"day": day, "demand_type": "exact", "units_sold": units}, 10, 25)
            if trial and trial["method"] == "sequence" and trial["adopted"]:
                adopted.append(trial)
        self.assertTrue(any(t["sequence"] == [8, 13] and t["units"] == 17 for t in adopted))
        for t in adopted:
            self.assertLess(t["proposedOn"], t["firstChecked"])
            self.assertEqual(t["patternError"], 0)
            self.assertEqual(t["usualError"], abs(t["units"] - 10) * t["checks"])
