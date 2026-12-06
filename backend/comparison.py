"""Score the registered suite from saved outcomes and captured decision inputs."""

import gzip
import json
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .replay import RecordRef, RecordSnapshot, ReplayBundle, SavedDecision, build_replay
from .scoring import Count, ROOT, SavedRun, score_run


REVISION = "3a0b2796ea2cb429a67275cdb2f2dfc747c511f3"
SCENARIOS = ("S1-clean-steady", "S3-campaign-transfer", "S5-regime-break")
CAMPAIGN = SCENARIOS[1]
REPLAY_DATE = date(2026, 12, 2)
DeliveryTiming = Literal["registered", "next-day"]
SAMPLE = ROOT / "backend/fixtures/comparison.json.gz"


class PublicEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    date: date
    sku: str
    arm: Literal["control", "context", "deterministic", "oracle"]
    orderQty: Count
    units_sold: Count
    listing_stock_start: Count
    listing_paused: bool


class ModelInput(BaseModel):
    """Seller-visible fields at the decision boundary. No simulator parameters."""

    model_config = ConfigDict(extra="forbid")
    listing_stock_start: Count
    units_sold: Count
    listing_paused: bool
    history: list[PublicEntry]
    available_records: list[RecordSnapshot]


class LoggedDecision(BaseModel):
    date: date
    sku: str
    orderQty: Count
    model_input: ModelInput | None = None
    cited_records: list[RecordRef]
    opening_receipts: Count | None = None
    proposed_order_qty: Count | None = None
    requested_pause: bool | None = None


class CapturedRun(SavedRun):
    delivery_timing: DeliveryTiming = "registered"
    world_id: str = Field(min_length=1)
    decisions: list[LoggedDecision]
    history_scope: Literal["shop", "sku"] = "shop"
    review_model: str | None = None


class Suite(BaseModel):
    delivery_timing: DeliveryTiming = "registered"
    source: Literal["fixture", "saved-run"]
    scenario_revision: Literal["3a0b2796ea2cb429a67275cdb2f2dfc747c511f3"]
    runs: list[CapturedRun]


def read_suite(path: Path):
    raw = path.read_bytes()
    if path.suffix == ".gz":
        raw = gzip.decompress(raw)
    return Suite.model_validate_json(raw)


def audit_decisions(run, config):
    """Validate log chronology, exact own-history suffix and supplied/cited evidence."""
    histories = {}
    points = set()
    replay = []
    allowed_skus = {sku["id"] for sku in config["skus"]}
    last_day = None
    for step in run.decisions:
        point = (step.date, step.sku)
        if point in points or (last_day and step.date < last_day):
            raise ValueError("Duplicate or out-of-order decision.")
        if step.sku not in allowed_skus or not config["horizon"]["start"] <= step.date.isoformat() <= config["horizon"]["end"]:
            raise ValueError(f"Unexpected decision point {point}.")
        last_day = step.date
        points.add(point)
        view = step.model_input
        if run.arm in ("control", "context"):
            previous = histories.setdefault(step.sku if run.history_scope == "sku" else None, [])
            if view is None:
                raise ValueError(f"Missing model input at {point}.")
            if previous and (not view.history or view.history != previous[-len(view.history):]):
                raise ValueError(f"Episode history differs from this arm's earlier decisions at {point}.")
            if not previous and view.history:
                raise ValueError("First decision has an unverified episode history.")
            proposed = step.proposed_order_qty if step.proposed_order_qty is not None else step.orderQty
            previous.append(PublicEntry(date=step.date, sku=step.sku, arm=run.arm, orderQty=proposed,
                                        **view.model_dump(exclude={"history", "available_records"})))
        item = SavedDecision(seed=run.seed, arm=run.arm, orderQty=step.orderQty,
                             available_records=view.available_records if view else [],
                             cited_records=step.cited_records)
        if run.scenario_id == CAMPAIGN and point == (REPLAY_DATE, "C"):
            replay.append(item)
    return points, replay


def summarize_pair(arms):
    compared = [arms["control"], arms["context"]]
    for status in ("Incomplete", "Breach"):
        affected = [score["arm"] for score in compared if score["status"] == status]
        if affected:
            return status, affected
    control, context = (score["total_cost"] for score in compared)
    if control == context:
        return "Tie", []
    return ("Control win" if control < context else "Context win"), []


def compare(suite: Suite):
    configs = {s: json.loads((ROOT / "scenarios" / f"{s}.json").read_bytes()) for s in SCENARIOS}
    captures = {}
    for run in suite.runs:
        if run.delivery_timing != suite.delivery_timing:
            raise ValueError("Run and suite have different delivery timing.")
        config = configs.get(run.scenario_id)
        key = (run.scenario_id, run.seed, run.arm)
        if not config or run.seed not in config["seeds"] or key in captures:
            raise ValueError(f"Unexpected or duplicate run: {key}")
        captures[key] = run

    scenarios = []
    decisions = []
    for name, config in configs.items():
        start = date.fromisoformat(config["horizon"]["start"])
        end = date.fromisoformat(config["horizon"]["end"])
        calendar = [start + timedelta(days=i) for i in range((end - start).days + 1)]
        seeds = []
        coverage = 0
        totals = dict.fromkeys(("control", "context", "oracle"), Decimal(0))
        for seed in config["seeds"]:
            arms, worlds, schedules = {}, set(), {}
            for arm in config["arms"]:
                run = captures.get((name, seed, arm))
                if not run:
                    arms[arm] = dict(arm=arm, status="Incomplete", known_breach=False, total_cost=None,
                                     missing_dates=calendar, issues=["Entire run missing"])
                    continue
                score = score_run(run)
                if run.review_model:
                    score["review_model"] = run.review_model
                del score["windows"]
                score["issues"] = []
                arms[arm] = score
                worlds.add(run.world_id)
                try:
                    points, saved = audit_decisions(run, config)
                    if not points:
                        raise ValueError("No decision log.")
                    if name == CAMPAIGN and not saved:
                        raise ValueError("Missing 2 December decision for SKU C.")
                    schedules[arm] = points
                    decisions.extend(saved)
                except ValueError as exc:
                    score["status"] = "Incomplete"
                    score["issues"].append(str(exc))
            if len(worlds) > 1 or len({frozenset(p) for p in schedules.values()}) > 1:
                raise ValueError(f"Unmatched worlds or decision points in {name}, seed {seed}.")
            outcome, affected = summarize_pair(arms)
            seeds.append(dict(seed=seed, arms=arms, outcome=outcome, affected=affected))
            if all(arms[a]["status"] == "Eligible" for a in totals):
                coverage += 1
                for arm in totals:
                    totals[arm] += arms[arm]["total_cost"]
        denominator = totals["control"] - totals["oracle"]
        gap = (totals["control"] - totals["context"]) / denominator if denominator else None
        scenarios.append(dict(id=name, seeds=seeds, eligible_seeds=coverage, gap_closed=gap,
                              totals=totals, outcomes=Counter(row["outcome"] for row in seeds)))
    replay = build_replay(ReplayBundle(source=suite.source, scenario_id=CAMPAIGN, sku="C",
                                       date=REPLAY_DATE.isoformat(), decisions=decisions))
    return dict(source=suite.source, scenario_revision=suite.scenario_revision, delivery_timing=suite.delivery_timing,
                scenarios=scenarios, replay=replay)
