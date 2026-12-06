import hashlib
import json
import subprocess
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic import ValidationError

from backend.comparison import CAMPAIGN, ROOT, SAMPLE, ModelInput, compare, read_suite


class ComparisonTests(unittest.TestCase):
    def test_single_seed_collection_through_cli(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "s3.json.gz"
            subprocess.run([sys.executable, "-m", "backend.collect_runs", "--fixture",
                            "--scenario", CAMPAIGN, "--seed", "1", "--output", str(path)],
                           cwd=ROOT, check=True, capture_output=True)
            suite = read_suite(path)
        self.assertEqual(len(suite.runs), 4)
        self.assertEqual({(r.scenario_id, r.seed, r.arm) for r in suite.runs},
                         {(CAMPAIGN, 1, arm) for arm in ("control", "context", "deterministic", "oracle")})
        report = compare(suite)
        self.assertEqual(len(report["replay"]["seeds"][1]["decisions"]), 4)

    @classmethod
    def setUpClass(cls):
        cls.suite = read_suite(SAMPLE)
        cls.report = compare(cls.suite)

    def test_registered_matrix_and_hand_calculated_result(self):
        self.assertEqual(self.report["source"], "fixture")
        self.assertEqual(len(self.suite.runs), 60)
        for scenario in self.report["scenarios"]:
            self.assertEqual(sum(scenario["outcomes"].values()), 5)
            for row in scenario["seeds"]:
                self.assertEqual(set(row["arms"]), {"control", "context", "deterministic", "oracle"})
        steady, campaign, regime = self.report["scenarios"]
        self.assertIsNone(steady["gap_closed"])
        self.assertLess(regime["gap_closed"], 0)
        self.assertEqual(regime["seeds"][4]["affected"], ["control"])
        self.assertEqual(str(regime["seeds"][4]["arms"]["control"]["missing_dates"][0]), "2026-06-08")
        self.assertEqual(campaign["totals"], {"control": 500, "context": 440, "oracle": 400})
        self.assertEqual(float(campaign["gap_closed"]), 0.6)
        self.assertEqual(campaign["eligible_seeds"], 4)
        self.assertEqual([row["outcome"] for row in campaign["seeds"]],
                         ["Context win", "Tie", "Control win", "Context win", "Breach"])
        self.assertEqual(campaign["seeds"][4]["affected"], ["context"])
        self.assertTrue(all(not seed["errors"] for seed in self.report["replay"]["seeds"].values()))

    def test_both_breach_and_missing_oracle(self):
        suite = self.suite.model_copy(deep=True)
        suite.runs = [r for r in suite.runs if not (r.scenario_id == CAMPAIGN and r.seed == 1 and r.arm == "oracle")]
        control = next(r for r in suite.runs if r.scenario_id == CAMPAIGN and r.seed == 5 and r.arm == "control")
        for day in control.days[:7]:
            day.non_fulfilled_orders = 1
        campaign = compare(suite)["scenarios"][1]
        self.assertEqual(campaign["eligible_seeds"], 3)
        self.assertEqual(campaign["seeds"][0]["outcome"], "Context win")
        self.assertIsNone(campaign["seeds"][0]["arms"]["oracle"]["total_cost"])
        self.assertEqual(campaign["seeds"][0]["arms"]["oracle"]["missing_dates"],
                         [date(2026, 6, 1) + timedelta(days=i) for i in range(187)])
        self.assertEqual(campaign["seeds"][4]["affected"], ["control", "context"])
        self.assertEqual(campaign["outcomes"]["Breach"], 1)

    def test_missing_decision_affects_score_and_replay(self):
        suite = self.suite.model_copy(deep=True)
        run = next(r for r in suite.runs if r.scenario_id == CAMPAIGN and r.seed == 1 and r.arm == "context")
        run.decisions.pop()
        report = compare(suite)
        self.assertEqual(report["scenarios"][1]["seeds"][0]["outcome"], "Incomplete")
        self.assertIn("Missing context", report["replay"]["seeds"][1]["errors"][0])

    def test_known_breaches_remain_visible_for_incomplete_arms(self):
        suite = self.suite.model_copy(deep=True)
        for run in suite.runs:
            if run.scenario_id != CAMPAIGN or run.seed != 1 or run.arm not in ("control", "context"):
                continue
            for day in run.days[:7]:
                day.total_orders = 10
                day.non_fulfilled_orders = 1
            if run.arm == "control":
                run.days[7].total_orders = None
            else:
                run.decisions.pop()

        campaign = compare(suite)["scenarios"][1]
        row = campaign["seeds"][0]
        self.assertEqual(row["outcome"], "Incomplete")
        self.assertEqual(row["affected"], ["control", "context"])
        self.assertEqual(campaign["eligible_seeds"], 3)
        for arm in ("control", "context"):
            self.assertEqual(row["arms"][arm]["status"], "Incomplete")
            self.assertTrue(row["arms"][arm]["known_breach"])
        self.assertFalse(row["arms"]["oracle"]["known_breach"])

    def test_model_input_boundary_and_cross_arm_history(self):
        suite = self.suite.model_copy(deep=True)
        run = next(r for r in suite.runs if r.scenario_id == CAMPAIGN and r.seed == 1 and r.arm == "context")
        view = run.decisions[1].model_input
        with self.assertRaises(ValidationError):
            ModelInput.model_validate(view.model_dump() | {"true_demand": 24})
        view.history[0].arm = "control"
        row = compare(suite)["scenarios"][1]["seeds"][0]
        self.assertEqual(row["outcome"], "Incomplete")
        self.assertIn("history", row["arms"]["context"]["issues"][0])

    def test_unmatched_worlds(self):
        suite = self.suite.model_copy(deep=True)
        suite.runs[0].world_id = "different-demand-sequence"
        with self.assertRaisesRegex(ValueError, "Unmatched worlds"):
            compare(suite)

    def test_next_day_baselines_and_receipts(self):
        suite = read_suite(ROOT / "runs/next-day-baselines.json.gz")
        self.assertEqual(suite.delivery_timing, "next-day")
        registered = read_suite(ROOT / "runs/registered-baselines.json.gz")
        expected = {(r.scenario_id, r.seed, r.arm): r.world_id for r in registered.runs}
        self.assertEqual({(r.scenario_id, r.seed, r.arm): r.world_id for r in suite.runs}, expected)
        for run in suite.runs:
            due = dict.fromkeys("ABC", 0)
            self.assertEqual(len(run.decisions), 561)
            for decision in run.decisions:
                self.assertEqual(decision.opening_receipts, due[decision.sku])
                due[decision.sku] = decision.orderQty
        report = compare(suite)
        opening = next(s for s in report["scenarios"] if s["id"] == CAMPAIGN)["seeds"][0]
        self.assertEqual(str(opening["arms"]["deterministic"]["total_cost"]), "31950.35")
        self.assertEqual(str(opening["arms"]["oracle"]["total_cost"]), "1914.25")
        self.assertEqual(opening["outcome"], "Incomplete")
        self.assertEqual(report["delivery_timing"], "next-day")
        suite.runs[0].delivery_timing = "registered"
        with self.assertRaisesRegex(ValueError, "different delivery timing"):
            compare(suite)

    def test_public_command_is_repeatable(self):
        command = [sys.executable, "-m", "backend.reproduce", "--json"]
        def digest():
            return hashlib.sha256(subprocess.check_output(command, cwd=ROOT)).digest()
        self.assertEqual(digest(), digest())

    def test_saved_baseline_demo(self):
        command = [sys.executable, "-m", "backend.reproduce", "--json", "--bundle",
                   "runs/S3-seed-1-comparison.json.gz"]
        report = json.loads(subprocess.check_output(command, cwd=ROOT))
        self.assertEqual(report["source"], "saved-run")
        scenario = next(s for s in report["scenarios"] if s["id"] == CAMPAIGN)
        row = scenario["seeds"][0]
        self.assertEqual(row["outcome"], "Incomplete")
        self.assertIsNone(scenario["gap_closed"])
        decisions = report["replay"]["seeds"]["1"]["decisions"]
        self.assertEqual(set(decisions), {"deterministic", "oracle"})
        for arm, cost, qty in [("deterministic", 8972.70, 2), ("oracle", 2147.05, 0)]:
            score = row["arms"][arm]
            self.assertEqual(score["total_cost"], cost)
            self.assertFalse(score["partial_costs"])
            self.assertEqual(len(score["missing_dates"]), 187)
            self.assertIsNone(score["downtime_minutes"])
            self.assertEqual(score["status"], "Incomplete")
            self.assertEqual(decisions[arm]["orderQty"], qty)
        for arm in ["control", "context"]:
            self.assertIsNone(row["arms"][arm]["total_cost"])
