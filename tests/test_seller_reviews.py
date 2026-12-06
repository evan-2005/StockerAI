from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from backend.stock_review import StockReviewSimulator


DAY = date(2026, 12, 2)


def simulator(**options):
    settings = dict(sku="A", supplier_id="MY-1", first_day=DAY, initial_stock=26,
                    authorized_units=30, supplier=lambda d, s, q: q,
                    holding_cost_per_unit_day=Decimal("0.05"), order_fixed_cost=Decimal("3"),
                    review_supplier_cap=True)
    return StockReviewSimulator(**(settings | options))


class SellerAnswerReviewTests(unittest.TestCase):
    def test_disclosed_cap_only_limits_larger_purchases_and_is_reused(self):
        from backend.seller_review import SellerAnswer

        with TemporaryDirectory() as directory:
            run = simulator(arm="context", record_path=Path(directory) / "rules.db",
                            seller=lambda day, sku, question: SellerAnswer("standing_cap", 15))
            first = run.run_day(demand=18)
            self.assertEqual(first.accepted_units, 10)
            self.assertEqual([q["kind"] for q in first.seller_questions], ["supplier_cap"])
            answer, = first.seller_answers
            self.assertEqual((answer["units"], answer["valid_from"], answer["valid_until"]),
                             (15, DAY.isoformat(), None))
            later = run.run_day(demand=18)
            self.assertEqual(later.accepted_units, 15)
            self.assertFalse(later.seller_questions)
            record, = [r for r in later.records_supplied if r["kind"] == "supplier_cap"]
            self.assertIn(record["ref"], later.cited_records)
            self.assertEqual(later.seller_relevance[0]["fact_key"], answer["fact_key"])
            self.assertEqual(later.seller_relevance[0]["day"], later.day.isoformat())
            quiet = run.run_day(demand=0)
            self.assertEqual(quiet.decision.orderQty, 0)
            self.assertFalse(quiet.seller_questions)
            self.assertFalse(quiet.seller_relevance)

    def test_approval_is_exact_and_only_applies_to_one_purchase(self):
        from backend.seller_review import SellerAnswer

        with TemporaryDirectory() as directory:
            run = simulator(arm="context", record_path=Path(directory) / "rules.db", initial_stock=20,
                            authorized_units=10, review_supplier_cap=False)
            first = run.run_day(demand=19, seller_notice=SellerAnswer("purchase_approval", 18))
            self.assertEqual(first.accepted_units, 18)
            self.assertFalse(first.seller_questions)
            self.assertEqual(first.seller_answers[0]["valid_until"], first.day.isoformat())
            later = run.run_day(demand=18)
            self.assertEqual(later.decision.orderQty, 18)
            self.assertIsNone(later.submitted_units)
            self.assertFalse([r for r in later.records_supplied if r["kind"] == "purchase_approval"])
            wrong_quantity = simulator(initial_stock=20, authorized_units=0, review_supplier_cap=False)
            self.assertIsNone(wrong_quantity.run_day(
                demand=19, seller_notice=SellerAnswer("purchase_approval", 20)).submitted_units)

    def test_one_day_exception_expires_and_lasting_change_starts_on_effective_date(self):
        from backend.seller_review import SellerAnswer

        with TemporaryDirectory() as directory:
            def review(offset, notice=None):
                run = simulator(first_day=DAY + timedelta(days=offset), arm="context", run_id="shop",
                                history_days=0, record_path=Path(directory) / "rules.db",
                                initial_stock=20)
                return run.run_day(demand=19, seller_notice=notice)

            original = review(0, SellerAnswer("standing_cap", 15))
            self.assertEqual(original.accepted_units, 15)
            exception = review(1, SellerAnswer("cap_exception", 18))
            self.assertEqual(exception.accepted_units, 18)
            self.assertEqual(exception.seller_answers[0]["valid_until"], exception.day.isoformat())
            future = review(2, SellerAnswer("standing_cap", 12, DAY + timedelta(days=4)))
            self.assertEqual(future.accepted_units, 15)
            before = review(3)
            after = review(4)
            self.assertEqual((before.accepted_units, after.accepted_units), (15, 12))
            old, = [r for r in before.records_supplied if r["kind"] == "supplier_cap"]
            new, = [r for r in after.records_supplied if r["kind"] == "supplier_cap"]
            self.assertEqual((old["version"], new["version"], new["valid_from"]),
                             (1, 2, after.day.isoformat()))

    def test_smaller_acceptance_flags_moq_until_a_relevant_review_can_clarify(self):
        from backend.seller_review import SellerAnswer
        from backend.stock_review import SupplierResponse

        def supplier(day, sku, quantity):
            if day == DAY:
                if quantity < 12:
                    return SupplierResponse(0, sku, "below_moq", 12)
                return SupplierResponse(8, sku)
            return quantity

        with TemporaryDirectory() as directory:
            scope = dict(arm="context", history_days=0, run_id="moq", review_supplier_cap=False,
                         record_path=Path(directory) / "rules.db", supplier=supplier,
                         initial_stock=10, seller=lambda d, s, q: SellerAnswer("standing_moq", 6))
            first = simulator(**scope).run_day(demand=9)
            self.assertEqual(first.accepted_units, 8)
            quiet = simulator(**(scope | {"first_day": DAY + timedelta(days=1)})).run_day(demand=0)
            self.assertFalse(quiet.seller_questions)
            challenged, = [r for r in quiet.records_supplied if r["kind"] == "supplier_moq"]
            self.assertEqual(challenged["status"], "needs_verification")
            self.assertEqual(challenged["claim"], {"minimum": 12})
            self.assertEqual([e["accepted_units"] for e in challenged["evidence"]], [0, 8])
            verify = simulator(**(scope | {"first_day": DAY + timedelta(days=2)})).run_day(demand=9)
            self.assertEqual([q["kind"] for q in verify.seller_questions], ["supplier_moq"])
            self.assertEqual(verify.accepted_units, 8)
            later = simulator(**(scope | {"first_day": DAY + timedelta(days=3)})).run_day(demand=9)
            self.assertEqual(later.accepted_units, 8)
            self.assertFalse(later.seller_questions)
            confirmed, = [r for r in later.records_supplied if r["kind"] == "supplier_moq"]
            self.assertEqual(confirmed["claim"], {"minimum": 6})

    def test_unknown_cap_preserves_uncertainty_and_does_not_authorize_a_purchase(self):
        from backend.seller_review import SellerAnswer

        for limit, expected in ((0, None), (20, 18)):
            with self.subTest(limit=limit), TemporaryDirectory() as directory:
                run = simulator(arm="context", record_path=Path(directory) / "rules.db",
                                initial_stock=20, authorized_units=limit,
                                seller=lambda *args: SellerAnswer("unknown"))
                review = run.run_day(demand=19)
                self.assertEqual(review.accepted_units, expected)
                self.assertEqual(review.decision.question, "supplier_cap")
                self.assertTrue(review.decision.unchecked_cap)
                self.assertFalse([r for r in review.records_written if "cap" in r["kind"]])
                self.assertEqual(review.seller_answers[0]["kind"], "unknown")
                self.assertEqual(review.seller_answers[0]["fact_key"], review.seller_questions[0]["fact_key"])

    def test_supplier_recalculation_cannot_overrun_a_disclosed_cap(self):
        from backend.seller_review import SellerAnswer
        from backend.stock_review import SupplierResponse

        run = simulator(initial_stock=10, seller=lambda *args: SellerAnswer("standing_cap", 10),
                        supplier=lambda d, s, q: SupplierResponse(0, s, "below_moq", 12))
        tonight = run.run_day(demand=9)
        self.assertEqual([a.submitted_units for a in tonight.attempts], [8])
        self.assertEqual(tonight.decision.orderQty, 0)

    def test_model_cannot_invent_a_seller_limit_or_repeat_a_resolved_question(self):
        from backend.review_model import propose_review
        from backend.seller_review import SellerAnswer

        def unsupported(prompt, context):
            result = propose_review(prompt, context)
            if context["phase"] == "review":
                result["question"] = ["supplier_cap", "supplier_moq"]
            if context["phase"] == "seller_answer":
                for record in result["records"]:
                    record["claim"] = {"maximum": 100}
            return result

        with TemporaryDirectory() as directory:
            run = simulator(arm="context", history_days=0, record_path=Path(directory) / "rules.db",
                            initial_stock=20, model=unsupported)
            review = run.run_day(demand=19, seller_notice=SellerAnswer("standing_cap", 15))
            self.assertEqual(review.accepted_units, 15)
            self.assertFalse(review.seller_questions)
            self.assertFalse([r for r in review.records_written if "cap" in r["kind"]])
            self.assertEqual(len(review.discarded_proposals), 2)

    def test_scheduled_cap_takes_effect_after_an_intervening_standing_change(self):
        from backend.seller_review import SellerAnswer

        with TemporaryDirectory() as directory:
            scope = dict(arm="context", run_id="dated", record_path=Path(directory) / "rules.db",
                         initial_stock=20, history_days=0)
            def review(offset, notice=None):
                run = simulator(**scope, first_day=DAY + timedelta(days=offset))
                return run.run_day(demand=19, seller_notice=notice)

            review(0, SellerAnswer("standing_cap", 15))
            review(1, SellerAnswer("standing_cap", 12, DAY + timedelta(days=3)))
            self.assertEqual(review(2, SellerAnswer("standing_cap", 14)).accepted_units, 14)
            self.assertEqual(review(3).accepted_units, 12)

    def test_seller_answer_with_fractional_units_cannot_authorize_submission(self):
        from backend.seller_review import SellerAnswer

        attempts = []
        run = simulator(initial_stock=20, authorized_units=0, review_supplier_cap=False,
                        supplier=lambda d, s, q: attempts.append(q) or q)
        with self.assertRaisesRegex(ValueError, "whole"):
            run.run_day(demand=19, seller_notice=SellerAnswer("purchase_approval", 18.0))
        self.assertFalse(attempts)
