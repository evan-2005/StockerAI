from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from backend.stock_review import StockReviewSimulator


def simulator(**options):
    settings = dict(sku="A", first_day=date(2026, 12, 1), initial_stock=25, authorized_units=0,
                    supplier=lambda day, sku, units: units, unit_margin=Decimal(4),
                    holding_cost_per_unit_day=Decimal(".05"), order_fixed_cost=Decimal(3))
    return StockReviewSimulator(**(settings | options))


class OrdinaryDemandReviewTests(unittest.TestCase):
    def test_both_arms_distinguish_exact_sales_lower_bounds_and_unknown_demand(self):
        with TemporaryDirectory() as folder:
            for arm in ("control", "context"):
                with self.subTest(arm=arm):
                    run = simulator(arm=arm, record_path=Path(folder) / "review.sqlite")
                    for demand in (4, 5, 6, 100, 100):
                        review = run.run_day(demand=demand)
                    self.assertEqual([(row["day"], row["demand_type"], row["units_sold"])
                                      for row in review.demand_evidence], [
                        ("2026-12-01", "exact", 4), ("2026-12-02", "exact", 5),
                        ("2026-12-03", "exact", 6), ("2026-12-04", "lower_bound", 10),
                        ("2026-12-05", "unknown", 0)])
                    estimate = review.demand_estimate
                    self.assertEqual((estimate.daily_mean, estimate.observed_range, estimate.sample_count),
                                     (5, (4, 6), 3))
                    self.assertEqual(review.decision.orderQty, 5)

    def test_an_applicable_record_keeps_its_exact_days_after_recent_history_expires(self):
        with TemporaryDirectory() as folder:
            for arm in ("context", "control"):
                with self.subTest(arm=arm):
                    run = simulator(arm=arm, initial_stock=21, record_path=Path(folder) / "review.sqlite")
                    reviews = [run.run_day(demand=n) for n in (4, 5, 6, *([100] * 16))]
                    written = reviews[2].records_written
                    last = reviews[-1]
                    if arm == "context":
                        record, = written
                        self.assertEqual((record["kind"], record["claim"], record["status"]),
                                         ("ordinary_demand", {"expected_range": [4, 6]}, "active"))
                        self.assertEqual(last.records_supplied, written)
                        self.assertEqual(last.cited_records, (record["ref"],))
                        self.assertEqual([r["day"] for r in record["evidence"]],
                                         ["2026-12-01", "2026-12-02", "2026-12-03"])
                        # These dates overlap the Episode log on day four and have all left it by day 19.
                        for review in (reviews[3], last):
                            self.assertEqual((review.demand_estimate.sample_count,
                                              review.demand_estimate.daily_mean,
                                              review.decision.orderQty), (3, 5, 5))
                    else:
                        self.assertEqual((written, last.records_supplied), ((), ()))
                        self.assertEqual((last.demand_estimate.daily_mean, last.decision.orderQty),
                                         (None, 0))

    def test_invalid_proposals_leave_the_valid_version_and_restock_intact(self):
        from backend.review_model import propose_review

        def invalid_citations(prompt, context):
            output = propose_review(prompt, context)
            if context["phase"] == "review" and context["day"] == "2026-12-04":
                record, = context["records"]
                sources = [row["id"] for row in record["evidence"]]
                proposal = {**record, "evidence": sources}
                for fragment, replacement in (("run-1", "run-2"), ("/A/", "/B/"),
                                              ("12-01", "12-31"), ("12-01", "11-01")):
                    output["records"].append({**proposal, "evidence": [sources[0].replace(fragment, replacement)]})
                output["records"].append({**proposal, "sku": "B"})
                output["records"].append({**proposal, "decision_impact": "remember these sales"})
            return output

        with TemporaryDirectory() as folder:
            run = simulator(arm="context", initial_stock=21, run_id="run-1", model=invalid_citations,
                            record_path=Path(folder) / "review.sqlite")
            for n in (4, 5, 6):
                earlier = run.run_day(demand=n)
            challenged = run.run_day(demand=100)
            later = run.run_day(demand=100)
            self.assertEqual(challenged.records_written, ())
            self.assertEqual(challenged.discarded_proposals, (
                "Ordinary demand citation belongs to another Run.",
                "Ordinary demand citation belongs to another SKU.",
                "Ordinary demand citation is future-dated.",
                "Ordinary demand citation was not visible in this review.",
                "Ordinary demand proposal belongs to another SKU.",
                "Ordinary demand proposal lacks a supported future restock decision impact."))
            self.assertEqual(later.records_supplied, earlier.records_written)
            self.assertEqual((challenged.decision.orderQty, later.decision.orderQty), (5, 5))

    def test_a_model_proposal_without_a_change_to_the_future_restock_is_discarded(self):
        from backend.review_model import propose_review

        def propose_zero(prompt, context):
            reply = propose_review(prompt, context)
            reply["records"] = [{
                "kind": "ordinary_demand", "claim": {"expected_range": [0, 0]},
                "evidence": [context["observation"]["id"]], "confidence": "high",
                "decision_impact": {"decision": "ordinary_restock", "sku": "A",
                                    "closing_stock": 0, "proposed_units": 0},
                "falsifier": "New comparable days show positive sales."}]
            return reply

        with TemporaryDirectory() as folder:
            run = simulator(arm="context", model=propose_zero, record_path=Path(folder) / "review.sqlite")
            first = run.run_day(demand=0)
            self.assertEqual((first.demand_estimate.daily_mean, first.decision.orderQty), (0, 0))
            self.assertEqual(first.records_written, ())
            self.assertIn("decision impact", first.discarded_proposals[0])
            self.assertEqual(run.run_day(demand=0).records_supplied, ())

    def test_one_review_cannot_replace_its_new_record_with_a_second_initial_claim(self):
        from backend.review_model import propose_review

        def repeat(prompt, context):
            reply = propose_review(prompt, context)
            if reply["records"]:
                reply["records"].append({**reply["records"][0], "confidence": "high"})
            return reply

        with TemporaryDirectory() as folder:
            run = simulator(arm="context", model=repeat, record_path=Path(folder) / "review.sqlite")
            for n in (4, 5, 6):
                today = run.run_day(demand=n)
            self.assertEqual([r["version"] for r in today.records_written], [1])
            self.assertTrue(today.discarded_proposals)
            self.assertEqual(run.run_day(demand=7).records_supplied, today.records_written)

    def test_returned_evidence_cannot_change_a_subsequent_review(self):
        with TemporaryDirectory() as folder:
            run = simulator(arm="context", record_path=Path(folder) / "review.sqlite")
            first = run.run_day(demand=4)
            first.observation["units_sold"] = 200
            second = run.run_day(demand=5)
            second.demand_evidence[0]["units_sold"] = 300
            third = run.run_day(demand=6)
            self.assertEqual(third.demand_estimate.daily_mean, 5)
            self.assertEqual(third.records_written[0]["claim"]["expected_range"], [4, 6])
