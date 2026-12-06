from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from backend.stock_review import StockReviewSimulator


class DemandReassessmentTests(unittest.TestCase):
    def start_run(self, **options):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        settings = dict(sku="A", arm="context", first_day=date(2026, 12, 1), initial_stock=25,
                        authorized_units=100, supplier=lambda day, sku, units: units,
                        holding_cost_per_unit_day=Decimal(".05"), order_fixed_cost=Decimal(0),
                        record_path=Path(folder.name) / "records.sqlite")
        run = StockReviewSimulator(**(settings | options))
        for demand in (4, 4, 7):
            initial = run.run_day(demand=demand)
        original, = initial.records_written
        self.assertEqual(original["claim"], {"expected_range": [4, 7]})
        return run, original

    def test_sellout_above_the_range_flags_it_and_sellout_inside_is_inconclusive(self):
        run, original = self.start_run()
        high = run.run_day(demand=30)
        self.assertEqual((high.units_sold, high.closing_stock), (10, 0))
        flagged, = high.records_written
        self.assertEqual((flagged["status"], flagged["claim"]), ("flagged", original["claim"]))
        self.assertEqual(flagged["evidence"][-1], high.observation)
        self.assertEqual(original["status"], "active")

        inconclusive = run.run_day(demand=30)
        self.assertEqual((inconclusive.units_sold, inconclusive.closing_stock), (5, 0))
        self.assertEqual(inconclusive.records_supplied, (flagged,))
        self.assertEqual(inconclusive.records_written, ())
        self.assertEqual(inconclusive.decision.orderQty, 5)

    def test_second_high_day_beyond_recent_history_changes_tonights_purchase(self):
        from backend.stock_review import SupplierResponse

        def supplier(day, sku, units):
            if day.day == 7 and units < 18:
                return SupplierResponse(0, sku, "below_moq", 18)
            return units

        run, original = self.start_run(history_days=2, supplier=supplier, unit_margin=Decimal(3),
                                       holding_cost_per_unit_day=Decimal(1))
        high = run.run_day(demand=30)
        flagged, = high.records_written
        for _ in range(3):
            run.run_day(demand=30)
        trigger = run.run_day(demand=12)
        self.assertEqual((trigger.units_sold, trigger.closing_stock), (12, 6))
        # With the original estimate the MOQ would cost more than the additional sales.
        self.assertEqual((trigger.demand_estimate.daily_mean, trigger.demand_estimate.sample_count,
                          trigger.decision.orderQty, trigger.accepted_units), (12, 1, 18, 18))
        self.assertEqual(trigger.demand_reassessment["evidence"],
                         [high.observation["id"], trigger.observation["id"]])
        revised, = trigger.records_written
        self.assertEqual((revised["status"], revised["claim"], revised["supersedes"]),
                         ("active", {"expected_range": [12, 12]}, flagged["ref"]))
        for row in (*original["evidence"], high.observation, trigger.observation):
            self.assertIn(row, revised["evidence"])
        later = run.run_day(demand=12)
        self.assertIn(revised, later.records_supplied)
        self.assertEqual(later.demand_estimate.daily_mean, 12)

    def test_opposite_directions_require_distinct_pairs_before_changing_a_seller_question(self):
        run, _ = self.start_run(initial_stock=31, review_supplier_cap=True)
        high = run.run_day(demand=10)
        low = run.run_day(demand=3)
        self.assertEqual((high.records_written[0]["status"], low.records_written[0]["status"]),
                         ("flagged", "flagged"))
        self.assertEqual(low.records_written[0]["claim"], {"expected_range": [4, 7]})
        second_low = run.run_day(demand=2)
        self.assertEqual(second_low.demand_reassessment["evidence"],
                         [low.observation["id"], second_low.observation["id"]])
        self.assertEqual(second_low.demand_estimate.observed_range, (2, 3))
        self.assertEqual((second_low.decision.orderQty, second_low.seller_questions), (0, ()))

    def test_two_high_sellouts_reassess_but_keep_the_estimate_pending_exact_evidence(self):
        from backend.stock_review import SupplierResponse

        def supplier(day, sku, units):
            return SupplierResponse(0, sku, "below_moq", 12) if units < 12 else units

        run, original = self.start_run(supplier=supplier)
        high = run.run_day(demand=30)
        second = run.run_day(demand=30)
        self.assertEqual(second.demand_reassessment["action"], "reassess")
        self.assertEqual(second.demand_reassessment["evidence"],
                         [high.observation["id"], second.observation["id"]])
        self.assertEqual((second.demand_estimate.daily_mean, second.demand_estimate.sample_count,
                          second.accepted_units), (5, 3, 12))
        revised, = second.records_written
        self.assertEqual((revised["claim"], revised["status"]), (original["claim"], "flagged"))
        exact = run.run_day(demand=11)
        self.assertEqual((exact.demand_reassessment["action"], exact.demand_estimate.daily_mean),
                         ("reassess", 11))

    def test_unsupported_revisions_preserve_the_flagged_version_and_finish_the_order(self):
        from backend.review_model import propose_review

        def propose_invalid(prompt, context):
            reply = propose_review(prompt, context)
            if context["phase"] == "demand_revision" and context["day"] == "2026-12-05":
                valid, = reply["records"]
                first, today = valid["evidence"]
                reply["records"] = [
                    {**valid, "supersedes": valid["supersedes"].replace("@2", "@1")},
                    {**valid, "evidence": [first, today.replace("run-a", "run-b")]},
                    {**valid, "evidence": [first, today.replace("/A/", "/B/")]},
                    {**valid, "evidence": [first, today.replace("12-05", "12-06")]},
                    {**valid, "evidence": [today, today]},
                    {**valid, "claim": {"expected_range": [1000, 2000]}},
                    "an unstructured revision",
                ]
            return reply

        run, _ = self.start_run(initial_stock=40, model=propose_invalid, run_id="run-a")
        flagged, = run.run_day(demand=10).records_written
        review = run.run_day(demand=12)
        self.assertIsNone(review.demand_reassessment)
        self.assertEqual(review.records_written, ())
        self.assertEqual((review.decision.orderQty, review.accepted_units), (5, 5))
        for reason, fragment in zip(review.discarded_proposals,
                                    ("version", "another Run", "another SKU", "future-dated",
                                     "dated contradictions", "dated contradictions", "revision"),
                                    strict=True):
            self.assertIn(fragment, reason)
        self.assertEqual(run.run_day(demand=5).records_supplied, (flagged,))

    def test_unsupplied_cited_version_cannot_change_the_existing_record(self):
        from backend.review_model import propose_review

        def cite_wrong_version(prompt, context):
            reply = propose_review(prompt, context)
            if context["phase"] == "demand_revision":
                reply["cited_records"].append(reply["cited_records"][0].replace("@1", "@7"))
            return reply

        run, original = self.start_run(initial_stock=40, model=cite_wrong_version)
        today = run.run_day(demand=10)
        self.assertEqual(today.records_written, ())
        self.assertIsNone(today.demand_reassessment)
        self.assertIn("not supplied", " ".join(today.discarded_proposals))
        self.assertEqual(today.demand_estimate.sample_count, 4)
        self.assertEqual(run.run_day(demand=5).records_supplied, (original,))

    def test_a_recent_observation_still_counts_after_an_invalid_first_flag(self):
        from backend.review_model import propose_review

        def miss_first_flag(prompt, context):
            reply = propose_review(prompt, context)
            if context["phase"] == "demand_revision" and context["day"] == "2026-12-04":
                reply["records"][0]["action"] = "reassess"
            if context["phase"] == "review":
                reply["cited_records"] = []
            return reply

        run, original = self.start_run(initial_stock=40, model=miss_first_flag)
        high = run.run_day(demand=10)
        self.assertEqual(high.records_written, ())
        self.assertTrue(high.discarded_proposals)
        second = run.run_day(demand=12)
        self.assertEqual(second.demand_reassessment["action"], "reassess")
        self.assertEqual(second.cited_records, (original["ref"],))
        self.assertEqual((second.demand_estimate.daily_mean, second.accepted_units), (11, 8))
