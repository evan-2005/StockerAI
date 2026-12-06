"""Replay the deterministic arm against the registered S3 seed-1 trace."""

import json
from collections import defaultdict
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

from estimator import SalesDay, estimate, learn_campaign_lift
from policy import StockState, decide

ROOT = Path(__file__).resolve().parents[1]
TRACE_FILE = "S3-seed-1-baselines-9c31b7c1.json"


@lru_cache(maxsize=1)
def policy_trace():
    recorded = json.loads((ROOT / "runs" / TRACE_FILE).read_bytes())
    config = json.loads((ROOT / "scenarios" / (recorded["scenario_id"] + ".json")).read_bytes())
    campaigns = set(map(date.fromisoformat, config["shop"]["campaigns"]))
    leads = {sku["id"]: sku["lead_time_days"] for sku in config["skus"]}
    histories, replies, pending = defaultdict(list), defaultdict(dict), defaultdict(list)
    arm = recorded["runs"]["deterministic"]
    days = []
    for entry in arm["days"]:
        today = date.fromisoformat(entry["date"])
        decisions = {}
        for row in entry["rows"]:
            sku = row["id"]
            arriving = sum(qty for due, qty in pending[sku] if due == today)
            if arriving != row["arrived"]:
                raise ValueError(f"Receipt schedule diverged on {today}, SKU {sku}")
            pending[sku] = [(due, qty) for due, qty in pending[sku] if due > today]
            stock = StockState(row["available"], listing_paused=row["paused"],
                               confirmed_inbound=tuple(pending[sku]))
            history, answers = histories[sku], replies[sku]
            decision = decide(today, history, campaigns, stock, answers)
            recorded_question = arm["questions"].get(entry["date"] + sku)
            if decision.question != recorded_question or decision.orderQty != row["proposed"]:
                raise ValueError(f"Policy diverged from recorded proposal on {today}, SKU {sku}")
            demand = estimate(history, today, campaigns)
            lift = learn_campaign_lift(history, today, campaigns)
            available_all_day = not row["paused"] and row["available"] > row["sold"]
            decisions[sku] = {
                "sold": row["sold"], "eligible": available_all_day and today not in campaigns,
                "stock": stock.listing_stock, "inbound": sum(q for _, q in pending[sku]),
                "lead": answers.get("lead_time"), "cap": answers.get("supplier_cap"),
                "samples": demand.sample_count,
                "mean": float(demand.daily_mean) if demand.daily_mean is not None else None,
                "lift": float(lift) if lift is not None else None, "question": decision.question,
                "reason": decision.reason, "pause": decision.pauseListing,
                "proposal": decision.orderQty, "accepted": row["order"],
            }
            if decision.question:
                answers[decision.question] = (leads[sku] if decision.question == "lead_time"
                                              else config["seller"]["supplier_cap"][sku])
            if row["order"]:
                pending[sku].append((today + timedelta(days=leads[sku]), row["order"]))
            history.append(SalesDay(today, row["sold"], available_all_day))
        days.append({"date": entry["date"], "decisions": decisions})
    return {"scenario": recorded["scenario_id"], "seed": recorded["seed"], "days": days}
