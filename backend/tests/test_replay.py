import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.main import app
from backend.replay import SAMPLE


class CampaignReplayTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "replay.json"
        env = patch.dict(os.environ, {"S3_REPLAY_FILE": str(self.path)})
        env.start()
        self.addCleanup(env.stop)
        self.bundle = json.loads(SAMPLE.read_bytes())

    def replay(self):
        self.path.write_text(json.dumps(self.bundle), encoding="utf-8")
        return self.client.get("/api/evaluation/replay")

    def test_all_seeds_including_equal_and_zero_orders(self):
        replay = self.replay().json()
        self.assertEqual((replay["source"], replay["date"], replay["sku"]),
                         ("fixture", "2026-12-02", "C"))
        self.assertEqual(list(replay["seeds"]), ["1", "2", "3", "4", "5"])
        for seed in replay["seeds"].values():
            self.assertEqual(seed["errors"], [])
            self.assertEqual(set(seed["decisions"]), {"context", "control", "oracle", "deterministic"})
        for seed, qty in [("2", 12), ("3", 0)]:
            decisions = replay["seeds"][seed]["decisions"]
            self.assertEqual([decisions[a]["orderQty"] for a in ("control", "context")], [qty, qty])
        third = replay["seeds"]["3"]["decisions"]["context"]
        self.assertTrue(third["available_records"])
        self.assertEqual(third["cited_records"], [])

    def test_resolve_exact_snapshot_even_after_later_revision(self):
        self.bundle["source"] = "saved-run"
        context = next(d for d in self.bundle["decisions"] if d["seed"] == 1 and d["arm"] == "context")
        original = context["available_records"][0].copy()
        revision = original | {"version": 2, "claim": "Revised evidence in a later decision."}
        for decision in self.bundle["decisions"]:
            if decision["seed"] == 2 and decision["arm"] == "context":
                decision["available_records"] = [revision]
                decision["cited_records"] = [{"id": revision["id"], "version": 2}]
        replay = self.replay().json()
        self.assertEqual(replay["source"], "saved-run")
        self.assertEqual(replay["seeds"]["1"]["decisions"]["context"]["cited_records"], [original])
        self.assertEqual(replay["seeds"]["2"]["decisions"]["context"]["cited_records"], [revision])

    def test_missing_required_decision_is_explicit_and_other_seeds_remain_available(self):
        self.bundle["decisions"] = [d for d in self.bundle["decisions"]
                                    if (d["seed"], d["arm"]) != (1, "context")]
        replay = self.replay().json()
        self.assertNotIn("context", replay["seeds"]["1"]["decisions"])
        self.assertIn("Missing context decision for S3 seed 1", replay["seeds"]["1"]["errors"][0])
        self.assertEqual(replay["seeds"]["2"]["errors"], [])

    def test_invalid_citation_and_duplicate_decision_are_reported(self):
        original = next(d for d in self.bundle["decisions"] if d["arm"] == "context")
        original["cited_records"][0]["version"] = 99
        response = self.replay()
        self.assertEqual(response.status_code, 422)
        self.assertIn("outside its supplied records", response.json()["detail"])
        original["cited_records"] = []
        self.bundle["decisions"].append(original)
        self.assertIn("Duplicate context decision", self.replay().json()["detail"])
