from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from backend.stock_review import StockReviewSimulator, SupplierResponse


DAY = date(2026, 12, 2)


def minimum_twelve(day, sku, quantity):
    if quantity < 12:
        return SupplierResponse(0, sku=sku, reason="below_moq", minimum=12)
    return SupplierResponse(quantity, sku=sku)


def simulator(supplier=minimum_twelve, **options):
    settings = dict(sku="A", first_day=DAY, initial_stock=10, authorized_units=12,
                    supplier=supplier, supplier_id="MY-1", unit_margin=Decimal("4"),
                    holding_cost_per_unit_day=Decimal("0.05"), order_fixed_cost=Decimal("3"))
    return StockReviewSimulator(**(settings | options))


class SupplierMinimumReviewTests(unittest.TestCase):
    def test_timely_disclosure_allows_one_authorized_economic_revision(self):
        run = simulator()
        review = run.run_day(demand=9)
        self.assertEqual([a.submitted_units for a in review.attempts], [8, 12])
        self.assertEqual([a.response.accepted_units for a in review.attempts], [0, 12])
        self.assertEqual((review.decision.orderQty, review.accepted_units, review.restock_fee),
                         (12, 12, Decimal("3")))
        self.assertIsNone(review.decision.question)
        self.assertEqual(run.run_day(demand=0).delivered_units, 12)

    def test_only_context_reuses_a_dated_disclosure_outside_recent_episodes(self):
        with TemporaryDirectory() as directory:
            database = Path(directory) / "records.sqlite3"
            for arm, expected in (("context", [12]), ("control", [5, 12])):
                with self.subTest(arm=arm):
                    run = simulator(arm=arm, run_id=arm, record_path=database, history_days=1)
                    first = run.run_day(demand=9)
                    second = run.run_day(demand=2)
                    later = run.run_day(demand=10)
                    self.assertEqual(first.records_supplied, ())
                    self.assertFalse(second.attempts)
                    self.assertEqual([a.submitted_units for a in later.attempts], expected)
                    if arm == "context":
                        record, = later.records_supplied
                        self.assertEqual((record["kind"], record["claim"], record["version"]),
                                         ("supplier_moq", {"minimum": 12}, 1))
                        self.assertEqual(record["evidence"][0]["day"], DAY.isoformat())
                        self.assertEqual(later.cited_records, (record["ref"],))
                    else:
                        self.assertEqual(later.records_supplied, ())
            fresh = simulator(arm="context", run_id="fresh", record_path=database, history_days=1)
            self.assertEqual(fresh.run_day(demand=9).records_supplied, ())

    def test_supplier_response_changes_only_permitted_actions_and_supported_claims(self):
        cases = [
            # name, first reply, permissions, margin, final proposal, attempts, learns MOQ
            ("unprofitable", minimum_twelve, 12, "0.10", 0, [8], True),
            ("permission withheld", minimum_twelve, 8, "4", 12, [8], True),
            ("late disclosure", lambda d, s, q: SupplierResponse(
                0, s, "below_moq", 12, before_cutoff=False), 12, "4", 8, [8], True),
            ("bare rejection", lambda d, s, q: SupplierResponse(0), 12, "4", 8, [8], False),
            ("unrelated SKU", lambda d, s, q: SupplierResponse(
                0, "B", "below_moq", 12), 12, "4", 8, [8], False),
            ("acceptance", lambda d, s, q: SupplierResponse(q, s), 12, "4", 8, [8], False),
            ("second rejection", lambda d, s, q: SupplierResponse(
                0, s, "below_moq", q + 4), 16, "4", 12, [8, 12], True),
        ]
        with TemporaryDirectory() as directory:
            for name, supplier, permission, margin, quantity, attempts, learned in cases:
                for arm in ("control", "context"):
                    with self.subTest(case=name, arm=arm):
                        run = simulator(supplier=supplier, authorized_units=permission, arm=arm,
                                        record_path=Path(directory) / "memory.db",
                                        unit_margin=Decimal(margin))
                        today = run.run_day(demand=9)
                        self.assertEqual(today.decision.orderQty, quantity)
                        self.assertEqual([a.submitted_units for a in today.attempts], attempts)
                        self.assertEqual(bool(today.records_written), arm == "context" and learned)
                        self.assertEqual(today.restock_fee, 3 if name == "acceptance" else 0)
                        self.assertEqual(run.run_day(demand=0).delivered_units,
                                         8 if name == "acceptance" else 0)

    def test_disk_records_are_visible_only_inside_their_run_supplier_sku_and_dates(self):
        from datetime import timedelta

        with TemporaryDirectory() as directory:
            scope = dict(arm="context", run_id="run-1", record_path=Path(directory) / "memory.db")
            simulator(**scope).run_day(demand=9)
            later = DAY + timedelta(days=1)
            cases = [
                (dict(first_day=later), [12]),
                (dict(first_day=later, supplier_id="other"), [8, 12]),
                (dict(first_day=later, sku="B"), [8, 12]),
                (dict(first_day=later, run_id="run-2"), [8, 12]),
                (dict(first_day=DAY - timedelta(days=1)), [8, 12]),
            ]
            for other, expected in cases:
                with self.subTest(other=other):
                    review = simulator(**(scope | other)).run_day(demand=9)
                    self.assertEqual([a.submitted_units for a in review.attempts], expected)

    def test_model_sees_only_its_own_visible_evidence_with_equal_history(self):
        from backend.review_model import propose_review

        seen = {}
        with TemporaryDirectory() as directory:
            for arm in ("control", "context"):
                calls = []
                def capture(prompt, context):
                    calls.append((prompt, context))
                    return propose_review(prompt, context)

                run = simulator(arm=arm, model=capture, run_id="paired", history_days=1,
                                record_path=Path(directory) / "memory.db")
                run.run_day(demand=9)
                run.run_day(demand=1000)  # sellout censors everything above 13
                seen[arm] = calls

        for arm, calls in seen.items():
            self.assertEqual(len(calls[0][1]["episodes"]), 0)
            self.assertEqual(calls[1][1]["supplier_response"]["minimum"], 12)
            next_review = [ctx for _, ctx in calls if ctx["phase"] == "review"][1]
            self.assertEqual(len(next_review["episodes"]), 1)
            self.assertEqual(next_review["observation"]["units_sold"], 13)
            self.assertNotIn("1000", str(calls))
        self.assertEqual([prompt for prompt, _ in seen["control"]],
                         [prompt for prompt, _ in seen["context"]])
        self.assertEqual([{k: v for k, v in ctx.items() if k != "records"} for _, ctx in seen["control"]],
                         [{k: v for k, v in ctx.items() if k != "records"} for _, ctx in seen["context"]])

    def test_minimum_is_valued_against_expected_sales_before_rounding_whole_orders(self):
        run = simulator(unit_margin=Decimal("1"), holding_cost_per_unit_day=Decimal("0"),
                        order_fixed_cost=Decimal("3.60"))
        run.run_day(demand=3)
        tonight = run.run_day(demand=6)
        # Mean 4.5 minus one unit on hand leaves 3.5 expected incremental sales.
        self.assertEqual([a.submitted_units for a in tonight.attempts], [4])
        self.assertEqual((tonight.decision.orderQty, tonight.restock_fee), (0, 0))

    def test_latest_of_two_disclosures_governs_the_next_review_for_both_arms(self):
        def changing_supplier(day, sku, quantity):
            minimum = 12 if day == DAY and quantity == 8 else 16
            if quantity < minimum:
                return SupplierResponse(0, sku, "below_moq", minimum)
            return SupplierResponse(quantity, sku)

        with TemporaryDirectory() as directory:
            for arm in ("control", "context"):
                run = simulator(changing_supplier, authorized_units=16, arm=arm,
                                record_path=Path(directory) / "memory.db")
                first = run.run_day(demand=9)
                self.assertEqual([a.submitted_units for a in first.attempts], [8, 12])
                later = run.run_day(demand=1)
                self.assertEqual([a.submitted_units for a in later.attempts], [16])
                if arm == "context":
                    record, = later.records_supplied
                    self.assertEqual((record["version"], record["claim"]), (2, {"minimum": 16}))

    def test_malformed_model_reply_preserves_valid_rules_and_explicit_empty_citations(self):
        from backend.review_model import propose_review

        def malformed_after_first_day(prompt, context):
            if context["day"] == DAY.isoformat():
                return propose_review(prompt, context)
            raise ValueError("invalid JSON")

        with TemporaryDirectory() as directory:
            run = simulator(arm="context", history_days=0, model=malformed_after_first_day,
                            record_path=Path(directory) / "memory.db")
            run.run_day(demand=9)
            later = run.run_day(demand=9)
            self.assertEqual([a.submitted_units for a in later.attempts], [12])
            self.assertEqual(later.cited_records, ())
            self.assertTrue(later.discarded_proposals)
            self.assertEqual([r["version"] for r in later.records_supplied], [1])
