import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.memory_replay import replay_example


class FrozenReviewTests(unittest.TestCase):
    def test_dropping_only_the_demand_version_changes_the_estimate_and_can_leave_the_order_equal(self):
        for minimum, expected_orders in ((0, [4, 5]), (12, [12, 12])):
            with self.subTest(minimum=minimum):
                replay = replay_example(minimum)
                kept, omitted = (replay[k] for k in ("with_record", "without_record"))
                self.assertEqual([r["demand_estimate"]["daily_mean"] for r in (kept, omitted)], ["5", "6"])
                self.assertEqual([r["submitted_units"] for r in (kept, omitted)], expected_orders)
                self.assertEqual(kept["observation"], omitted["observation"])
                target = replay["target_ref"]
                self.assertEqual([row for row in kept["records_supplied"] if row["ref"] != target],
                                 omitted["records_supplied"])
                self.assertEqual(kept["model_calls"][0]["input"]["episodes"],
                                 omitted["model_calls"][0]["input"]["episodes"])
                target_id, version = target.rsplit("@", 1)
                citation = {"id": target_id, "version": int(version)}
                self.assertIn(citation, kept["cited_records"])
                self.assertNotIn(citation, omitted["cited_records"])
                self.assertFalse(kept["decision"]["pauseListing"])


    def test_each_frozen_branch_starts_with_fresh_supplier_replies(self):
        from backend.memory_replay import FIRST_DAY, RATES, replay_close
        from backend.review_model import propose_review
        from backend.seller_review import SellerAnswer
        from backend.stock_review import StockReviewSimulator

        with TemporaryDirectory() as folder:
            sim = StockReviewSimulator(sku="A", first_day=FIRST_DAY, initial_stock=24,
                                       authorized_units=20, history_days=2, arm="context",
                                       record_path=Path(folder) / "source.db", supplier=lambda *args: 0, **RATES)
            for demand in (4, 5, 6):
                initial = sim.run_day(demand=demand)
            record, = initial.records_written
            sim.history_days = 0

            def fixtures():
                acceptances = iter((12, 0))
                return propose_review, lambda *args: next(acceptances), None

            result = replay_close(sim, demand=8, target_ref=record["ref"], fixture_factory=fixtures,
                                  seller_notice=SellerAnswer("standing_moq", 12))
            for side in ("with_record", "without_record"):
                review = result[side]
                self.assertEqual((review["submitted_units"], review["accepted_units"]), (12, 12))

    def test_kept_branch_reproduces_the_ongoing_review_without_writing_or_contacting_its_supplier(self):
        from backend.memory_replay import RATES, replay_close
        from backend.stock_review import StockReviewSimulator

        with TemporaryDirectory() as folder:
            sim = StockReviewSimulator(sku="A", first_day=date(2026, 12, 1), initial_stock=25,
                                       authorized_units=30, history_days=2, arm="context",
                                       record_path=Path(folder) / "source.db",
                                       supplier=lambda *args: self.fail("Live submission during replay"), **RATES)
            for demand in (4, 5, 6):
                original = sim.run_day(demand=demand)
            record, = original.records_written
            class LiveClient:
                def __deepcopy__(self, memo):
                    raise AssertionError("Replay copied the live client")

                def __call__(self, *args):
                    raise AssertionError("Replay called the live model")

            sim.model = LiveClient()
            fixture_model = lambda *_: {"records": [], "cited_records": []}
            supplier = lambda day, sku, units: units
            replay = replay_close(sim, demand=6, target_ref=record["ref"],
                                  fixture_factory=lambda: (fixture_model, supplier, None))
            self.assertEqual((sim.day, sim.stock), (date(2026, 12, 4), 10))
            self.assertEqual(sim.store.applicable(sim.run_id, sim.supplier_id, sim.sku, sim.day), [record])
            self.assertIsInstance(sim.model, LiveClient)
            sim.supplier = supplier
            sim.model = fixture_model
            expected = sim.run_day(demand=6)
            kept = replay["with_record"]
            self.assertEqual(kept["demand_estimate"]["daily_mean"], str(expected.demand_estimate.daily_mean))
            self.assertEqual(kept["decision"]["orderQty"], expected.decision.orderQty)
            self.assertEqual(kept["decision"]["pauseListing"], expected.decision.pauseListing)
            self.assertEqual(kept["accepted_units"], expected.accepted_units)
            self.assertEqual(kept["available_records"][0]["version"], 1)
            self.assertEqual(kept["cited_records"], [])


class MatchedOutcomeTests(unittest.TestCase):
    def test_complete_moq_pair_earns_the_same_profit_despite_different_submissions(self):
        from backend.memory_outcomes import matched_example

        pair = matched_example("simple-moq")
        control, context = (pair["runs"][arm] for arm in ("control", "context"))
        self.assertNotEqual(control["run_id"], context["run_id"])
        for run in pair["runs"].values():
            for review in run["reviews"]:
                for call in review["model_calls"]:
                    self.assertEqual(call["input"]["run_id"], run["run_id"])
                    for hidden_label in ("simple-moq", "control", "context"):
                        self.assertNotIn(hidden_label, str(call["input"]))
        self.assertEqual(pair["status"], "Tie")
        self.assertEqual(pair["context_minus_control_profit_rm"], "0.00")
        for run, expected in ((control, [1, 12]), (context, [12])):
            self.assertEqual(len(run["reviews"]), 7)
            self.assertEqual(len(run["days"]), 7)
            self.assertEqual(run["score"]["profit_rm"], "69.15")
            self.assertEqual(run["score"]["total_cost"], "10.85")
            self.assertEqual(run["score"]["windows"][-1]["orders"], 16)
            self.assertEqual(run["score"]["status"], "Eligible")
            self.assertEqual(run["reviews"][0]["records_supplied"], [])
            self.assertEqual([a["submitted_units"] for a in run["reviews"][1]["attempts"]], expected)
            self.assertEqual(run["days"][1]["restock_orders"], 1)
        self.assertTrue(all(not r["records_supplied"] for r in control["reviews"]))

    def test_run_retains_a_breach_when_the_next_window_has_no_orders(self):
        from backend.memory_outcomes import matched_example

        pair = matched_example("simple-guardrail")
        self.assertEqual((pair["status"], pair["affected_arms"]), ("Breach", ["control", "context"]))
        for run in pair["runs"].values():
            windows = run["score"]["windows"]
            self.assertTrue(run["score"]["known_breach"])
            self.assertEqual(run["score"]["daily_orders"], {
                day["date"]: {key: day[key] for key in ("total_orders", "non_fulfilled_orders")}
                for day in run["days"]
            })
            self.assertEqual([w["status"] for w in windows[:6]], ["Awaiting full window"] * 6)
            first, second = run["reviews"][:2]
            self.assertEqual((first["observation"]["demand_type"], first["observation"]["available_all_day"]),
                             ("lower_bound", False))
            self.assertEqual((first["demand_estimate"]["sample_count"], first["decision"]["orderQty"]), (0, 0))
            self.assertTrue(second["observation"]["listing_paused"])
            self.assertEqual(second["delivered_units"], 0)
            self.assertEqual([(w["non_fulfilled"], w["orders"], w["status"]) for w in windows[6:]],
                             [(1, 10, "Breach"), (0, 0, "N/A — no orders")])
            self.assertEqual(run["days"][0]["lost_units_by_sku"], {"A": 11})
            self.assertEqual([o["units"] for o in run["failed_buyer_orders"]], [11])
            self.assertTrue(run["reviews"][0]["observation"]["stock_cancellation"])
            self.assertTrue(run["reviews"][0]["decision"]["pauseListing"])
            self.assertEqual(run["reviews"][0]["units_sold"], 9)
            for review in run["reviews"]:
                for call in review["model_calls"]:
                    self.assertNotIn("non_fulfilled_orders", str(call["input"]))

    def test_count_repeats_against_later_relevant_reviews_after_a_dated_seller_reply(self):
        from backend.memory_outcomes import matched_example

        pair = matched_example("simple-cap")
        for arm, repeats in (("control", 1), ("context", 0)):
            run = pair["runs"][arm]
            counts = run["seller_questions"]
            self.assertEqual((counts["repeats"], counts["later_opportunities"]), (repeats, 1))
            fact = counts["by_fact"]["supplier/supplier/A/supplier_cap"]
            self.assertEqual((fact["repeats"], fact["later_opportunities"]), (repeats, 1))
            self.assertEqual(fact["later_review_dates"], ["2026-12-03"])
            self.assertEqual(run["reviews"][1]["seller_relevance"], [])
            self.assertEqual([r["accepted_units"] for r in run["reviews"]], [15, None, 15])

    def test_seller_can_request_a_cap_check_without_knowing_whether_one_exists(self):
        from backend.memory_outcomes import matched_example

        for scenario, expected_answer in (("simple-cap", "standing_cap"), ("simple-ordinary", "unknown")):
            pair = matched_example(scenario)
            for run in pair["runs"].values():
                first_question = next((r for r in run["reviews"] if r["seller_questions"]), None)
                self.assertIsNotNone(first_question, scenario)
                call = first_question["model_calls"][0]["input"]
                self.assertTrue(call["review_supplier_cap"])
                self.assertIn("supplier_cap", call["question_options"])
                self.assertEqual(first_question["seller_answers"][0]["kind"], expected_answer)
                if expected_answer == "unknown":
                    self.assertIsNone(first_question["seller_answers"][0]["units"])
                    self.assertFalse(any(r["kind"] == "supplier_cap" for r in first_question["records_written"]))

    def test_report_retains_the_context_loss_and_the_decision_cost_components(self):
        from backend.memory_outcomes import matched_example

        pair = matched_example("simple-ordinary")
        self.assertEqual((pair["status"], pair["context_minus_control_profit_rm"]), ("Control win", "-4.95"))
        for arm, expected in (("control", ("163.80", "21.20", "5", "15", "1.20")),
                              ("context", ("158.85", "26.15", "10", "15", "1.15"))):
            score = pair["runs"][arm]["score"]
            self.assertEqual(tuple(score[k] for k in ("profit_rm", "total_cost", "lost_margin", "order_cost",
                                                       "holding_cost")), expected)


class MemoryOutcomeCommandTests(unittest.TestCase):
    def test_cli_displays_a_frozen_comparison_and_writes_complete_offline_pairs(self):
        import gzip
        import json
        import subprocess
        import sys

        with TemporaryDirectory() as folder:
            replay = subprocess.run([sys.executable, "-m", "backend.memory_outcomes", "replay"],
                                    capture_output=True, text=True, check=True)
            self.assertIn("Without Record", replay.stdout)
            output = Path(folder) / "pairs.json"
            run = subprocess.run([sys.executable, "-m", "backend.memory_outcomes", "compare",
                                  "--scenario", "all", "--output", str(output)],
                                 capture_output=True, text=True, check=True)
            self.assertIn("simple-ordinary", run.stdout)
            evidence = json.loads(output.read_text())
            self.assertEqual(evidence["source"], "offline fixture model")
            self.assertEqual(len(evidence["pairs"]), 4)
            compressed = Path(folder) / "pairs.json.gz"
            subprocess.run([sys.executable, "-m", "backend.memory_outcomes", "compare", "--scenario", "all",
                            "--output", str(compressed)], capture_output=True, check=True)
            self.assertEqual(gzip.decompress(compressed.read_bytes()), output.read_bytes())
            saved = Path(__file__).resolve().parents[1] / "runs/simple-memory-runs.json.gz"
            self.assertTrue(gzip.decompress(saved.read_bytes()) == output.read_bytes(),
                            "Regenerate the saved offline evidence after policy changes.")
            for pair in evidence["pairs"]:
                self.assertEqual(pair["runs"]["control"]["world_id"], pair["runs"]["context"]["world_id"])
