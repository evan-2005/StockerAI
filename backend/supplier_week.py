"""Export the 30-day agent and fixed reorder runs for Live comparison."""

import json
import subprocess
from datetime import date
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.adaptive_demand import AdaptiveDemand
from backend.memory_replay import FIRST_DAY, RATES, capture_day, replay_close
from backend.restock_terms import SKU_DEFAULTS, RestockTerms
from backend.review_model import propose_review
from backend.scoring import ROOT, DailyOutcome, score_outcomes
from backend.stock_review import StockReviewSimulator


COMPARISON_DAYS = 30
PATTERNS = [
    ("steady", "Steady demand", [30] * COMPARISON_DAYS),
    ("rising", "Rising demand", [12 + 6 * i for i in range(COMPARISON_DAYS)]),
    ("spike", "Midweek spike", [90 if i % 7 == 3 else 20 for i in range(COMPARISON_DAYS)]),
]
INITIAL_STOCK = 100
SAFETY_STOCK_UNITS = 2
SELLOUT_GROWTH_PERCENT = 25
HISTORY_DAYS = 2


def supplier(day, sku, units):
    return units


def agent_week(arrivals, terms=RestockTerms()):
    frames = []
    replay = None
    with TemporaryDirectory() as folder:
        sim = StockReviewSimulator(
            arm="context", sku=terms.sku, run_id="busy-week-agent", first_day=FIRST_DAY,
            initial_stock=min(INITIAL_STOCK, terms.capacity_units), authorized_units=None, history_days=HISTORY_DAYS, safety_stock_units=SAFETY_STOCK_UNITS,
            restock_terms=terms, adaptive_demand=AdaptiveDemand(),
            sellout_growth_percent=SELLOUT_GROWTH_PERCENT,
            record_path=Path(folder) / "agent.db", supplier=supplier, **RATES)
        for index, buyers in enumerate(arrivals):
            record = None
            if index == 5 and index + 1 < len(arrivals):
                record = next((r for r in sim.store.applicable(sim.run_id, sim.supplier_id, sim.sku, sim.day)
                               if r["kind"] == "ordinary_demand"), None)
            if record:
                forks = replay_close(sim, target_ref=record["ref"], demand=buyers,
                                     fixture_factory=lambda: (propose_review, supplier, None))
                replay = {"date": sim.day.isoformat(), "record": record["ref"]}
                for key in ("with_record", "without_record"):
                    fork = forks[key]
                    order = fork["accepted_units"] or 0
                    replay[key] = {"ordered": order, "nextDayServed": min(arrivals[index + 1], fork["closing_stock"] + order)}
            review = capture_day(sim, demand=buyers)
            inputs = next(call["input"] for call in review["model_calls"] if call["input"]["phase"] == "review")
            cited = {f'{r["id"]}@{r["version"]}' for r in review["cited_records"]}
            records = review["records_written"] + [r for r in review["records_supplied"] if r["ref"] in cited]
            demand = next((r for r in records if r["kind"] == "ordinary_demand"), None)
            estimate = review["demand_estimate"]["daily_mean"]
            frames.append({
                "date": review["day"], "sold": review["units_sold"], "closing": review["closing_stock"],
                "ordered": review["accepted_units"] or 0,
                "closingEstimate": float(Fraction(estimate)) if estimate is not None else None,
                "selloutTarget": inputs.get("sellout_target_units"),
                "forecast": inputs.get("forecast"), "patternTrial": inputs.get("pattern_trial"),
                "requested": inputs["policy_proposal"]["orderQty"], "limits": inputs["restock_limits"],
                "decisionReason": review["decision"]["reason"],
                "reassessment": (review["demand_reassessment"] or {}).get("action"),
                "received": review["delivered_units"], "proposed": review["decision"]["orderQty"],
                "submitted": review["submitted_units"], "observationType": review["observation"]["demand_type"],
                "exactDates": [row["day"] for row in review["demand_evidence"] if row["demand_type"] == "exact"],
                "recentDates": [ep["observation"]["day"] for ep in inputs["episodes"]] + [review["day"]],
                "record": None if demand is None else {
                    "ref": demand["ref"], "written": demand["written_on"],
                    "sales": [{"date": row["day"], "sold": row["units_sold"]} for row in demand["evidence"]
                              if row["available_all_day"]],
                },
            })
    return frames, replay


def score_frames(frames, rules, arrivals, sku):
    # One unit per buyer. A buyer reaching an empty shelf cannot place an order.
    outcomes = []
    served = 0
    margin = RATES["unit_margin"]
    for frame, buyers in zip(frames, arrivals, strict=True):
        day = date.fromisoformat(frame["date"])
        served += frame["sold"]
        outcomes.append(DailyOutcome(date=day, total_orders=frame["sold"], non_fulfilled_orders=0,
                                     restock_orders=int(frame["ordered"] > 0), closing_stock_units=frame["closing"],
                                     lost_units_by_sku={sku: buyers - frame["sold"]}, listing_downtime_minutes=None))
        score = score_outcomes(outcomes, start=FIRST_DAY, end=day, rules=rules, rates=RATES, margins={sku: margin})
        window = score["windows"][-1]
        frame.update(served=served, profit=str(served * margin - score["holding_cost"] - score["order_cost"]),
                     cost=str(score["total_cost"]), holding=str(score["holding_cost"]), fees=str(score["order_cost"]),
                     lost=str(score["lost_margin"]), nfr=window["nfr"], failed=window["non_fulfilled"],
                     orders=window["orders"], windowStatus=window["status"])


def recorded_week(arrivals, terms=RestockTerms()):
    agent, replay = agent_week(arrivals, terms)
    opening_stock = min(INITIAL_STOCK, terms.capacity_units)
    schedule = [{"date": a["date"], "items": [{"demand": buyers, "paused": False}]}
                for a, buyers in zip(agent, arrivals, strict=True)]
    fixed_run = subprocess.run(
        ["node", str(Path(__file__).with_name("fixed_week.mjs"))], check=True, capture_output=True, text=True,
        input=json.dumps({"schedule": schedule, "initialStock": opening_stock, "terms": terms.model_dump(mode="json"),
                          "rates": {key: float(value) for key, value in RATES.items()}}))
    fixed = json.loads(fixed_run.stdout)
    rules = json.loads((ROOT / "scenarios/S1-clean-steady.json").read_text())["marketplace"]
    for frames in (agent, fixed):
        score_frames(frames, rules, arrivals, terms.sku)
    return {"safetyStockUnits": SAFETY_STOCK_UNITS, "selloutGrowthPercent": SELLOUT_GROWTH_PERCENT,
            "terms": terms.model_dump(mode="json"), "skuDefaults": SKU_DEFAULTS, "initialStock": opening_stock,
            "priorReviews": HISTORY_DAYS, "judgeDemand": arrivals,
            "fixed": fixed, "agent": agent, "memoryReplay": replay}


if __name__ == "__main__":
    presets = [{"id": key, "name": name, "week": recorded_week(arrivals)} for key, name, arrivals in PATTERNS]
    print(json.dumps(presets, indent=2))
