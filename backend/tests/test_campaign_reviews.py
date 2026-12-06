import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.campaign_reviews import CampaignReviews
from backend.collect_runs import scenario_config
from backend.comparison import CAMPAIGN, ROOT, compare, read_suite
from backend.review_model import propose_review


class CampaignReviewTests(unittest.TestCase):
    def test_review_receives_only_visible_sku_history_and_public_calendar(self):
        seen = []

        def model(prompt, context):
            if context["phase"] == "review":
                seen.append(context)
            return propose_review(prompt, context)

        config = scenario_config(CAMPAIGN, "next-day")
        with TemporaryDirectory() as folder:
            reviews = CampaignReviews(config, 1, "control", model, Path(folder),
                                      lambda day, sku, quantity: quantity, 120)
            for day in ("2026-06-01", "2026-06-02"):
                for sku in ("A", "B"):
                    reviews.decide(dict(date=day, sku=sku, opening=10, sold=2, paused=False))
        self.assertEqual([len(c["episodes"]) for c in seen], [0, 0, 1, 1])
        for context in seen:
            self.assertEqual(context["campaign_dates"], config["shop"]["campaigns"])
            self.assertEqual(context["lead_time_days"], 1)
            self.assertEqual(context["records"], [])
            self.assertRegex(context["run_id"], r"^[0-9a-f]{64}$")
            self.assertTrue({"world", "demand", "seed", "arm", "campaign_lift"}.isdisjoint(context))
            for episode in context["episodes"]:
                self.assertEqual(episode["observation"]["sku"], context["sku"])

    def test_saved_next_day_seed_matches_baselines_and_replays_actual_citations(self):
        suite = read_suite(ROOT / "runs/S3-seed-1-offline-next-day.json.gz")
        baselines = read_suite(ROOT / "runs/next-day-baselines.json.gz")
        runs = {run.arm: run for run in suite.runs}
        for run in baselines.runs:
            if run.scenario_id == CAMPAIGN and run.seed == 1:
                self.assertEqual(run, runs[run.arm])
        self.assertEqual(len({r.world_id for r in runs.values()}), 1)
        self.assertTrue(all(len(r.decisions) == 187 * 3 for r in runs.values()))
        report = compare(suite)
        replay = report["replay"]["seeds"][1]
        self.assertEqual(replay["errors"], [])
        self.assertFalse(replay["decisions"]["control"]["available_records"])
        self.assertTrue(replay["decisions"]["context"]["cited_records"])
        arms = report["scenarios"][1]["seeds"][0]["arms"]
        self.assertEqual(arms["context"]["review_model"], "offline fixture model")
        self.assertTrue(all(score["status"] == "Incomplete" and not score["issues"] for score in arms.values()))
