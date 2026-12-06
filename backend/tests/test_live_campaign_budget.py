import sqlite3
import unittest
from contextlib import closing
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx
from openai import RateLimitError

from backend.live_campaign_seed import CAP, RESERVATION, bundle_path, invoke, ledger_path, reserve


class CampaignBudgetTests(unittest.TestCase):
    def setUp(self):
        self.db = self.enterContext(closing(sqlite3.connect(":memory:")))
        self.db.execute("CREATE TABLE calls(id INTEGER PRIMARY KEY, hash, day, sku, phase,"
                        "cost INTEGER, response_id, input, cached, output, proposal, seed INTEGER DEFAULT 1)")
        self.context = dict(day="2026-06-01", sku="A", phase="review")

    def test_followup_seeds_share_budget_but_save_separate_captures(self):
        seeds = range(2, 6)
        self.assertEqual(len({ledger_path(s) for s in seeds}), 1)
        self.assertNotEqual(ledger_path(1), ledger_path(2))
        self.assertEqual(len({bundle_path(s) for s in seeds}), 4)
        reserve(self.db, "seed-two", self.context, 2)
        self.assertEqual(self.db.execute("SELECT seed FROM calls").fetchone(), (2,))
        self.db.execute("INSERT INTO calls(cost) VALUES(?)", (CAP - 2*RESERVATION + 1,))
        self.db.commit()
        with self.assertRaisesRegex(RuntimeError, "cap"):
            reserve(self.db, "seed-five", self.context, 5)

    def test_last_request_must_fit_even_if_all_usage_is_uncached(self):
        self.db.execute("INSERT INTO calls(cost) VALUES(?)", (CAP - RESERVATION + 1,))
        self.db.commit()
        with self.assertRaisesRegex(RuntimeError, "cap"):
            reserve(self.db, "new", self.context)
        self.assertEqual(self.db.execute("SELECT count(*) FROM calls").fetchone(), (1,))

    def test_settle_from_usage_and_resume_without_network(self):
        model = Mock()
        model.request.return_value = SimpleNamespace(
            id="example",
            choices=[SimpleNamespace(finish_reason="stop",
                                     message=SimpleNamespace(content='{"records":[],"cited_records":[],"question":null}'))],
            usage=SimpleNamespace(prompt_tokens=1000, completion_tokens=10, total_tokens=1010))
        first = invoke(self.db, model, "prompt", self.context)
        self.assertEqual(invoke(self.db, None, "prompt", self.context), first)
        self.assertEqual(self.db.execute("SELECT cost FROM calls").fetchone(), (270000,))
        model.request.assert_called_once()
        with self.assertRaisesRegex(RuntimeError, "matching live response"):
            invoke(self.db, None, "different prompt", self.context)

    def test_keep_reservation_if_transport_fails_without_usage(self):
        model = Mock()
        model.request.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            invoke(self.db, model, "prompt", self.context)
        self.assertEqual(self.db.execute("SELECT cost,proposal FROM calls").fetchone(), (RESERVATION, None))

    @patch("backend.live_campaign_seed.time.sleep")
    def test_rate_rejection_releases_reservation_and_waits_before_retry(self, sleep):
        response = httpx.Response(429, headers={"retry-after": "8"}, request=httpx.Request("POST", "https://example.test/"))
        rejected = RateLimitError("Too many tokens", response=response, body={"code": "rate_limit_exceeded"})
        model = Mock()
        model.request.side_effect = [rejected, TimeoutError()]
        with self.assertRaises(TimeoutError):
            invoke(self.db, model, "prompt", self.context, 3)
        sleep.assert_called_once_with(8)
        self.assertEqual(self.db.execute("SELECT seed,cost FROM calls ORDER BY id").fetchall(),
                         [(3, 0), (3, RESERVATION)])
