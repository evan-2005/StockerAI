"""Collect deterministic and oracle runs with next-day delivery in Evan's simulator."""

import argparse
import gzip
import json
import subprocess
from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from estimator import SalesDay
from policy import StockState, decide
from policy.oracle import plan_oracle
from .collect_runs import scenario_config
from .comparison import CAMPAIGN, REVISION, ROOT, SCENARIOS, CapturedRun, Suite, compare
from .scoring import score_run
from .campaign_reviews import CampaignReviews


def capture(config, seed, world, world_id, arm, trace):
    stock = {s["id"]: s["initial_stock"] for s in config["skus"]}
    due = dict.fromkeys(stock, 0)
    days, decisions = [], []
    for day, demand_day in zip(trace, world, strict=True):
        if day["date"] != demand_day["date"]:
            raise ValueError("Mismatched simulator dates")
        lost = {}
        for sku, row, item in zip(config["skus"], day["rows"], demand_day["items"], strict=True):
            key = sku["id"]
            if row["id"] != key or row["arrived"] != due[key]:
                raise ValueError(f"Unexpected receipt on {day['date']} for {key}")
            due[key] = row["order"]
            stock[key] += row["arrived"] - row["sold"]
            lost[key] = item["demand"] - row["sold"]
            decisions.append(dict(date=day["date"], sku=key, opening_receipts=row["arrived"],
                                  orderQty=row["order"], cited_records=[]))
        days.append(dict(date=day["date"], closing_stock_units=sum(stock.values()),
                         total_orders=day["total_orders"], non_fulfilled_orders=day["non_fulfilled_orders"],
                         restock_orders=sum(row["order"] > 0 for row in day["rows"]),
                         lost_units_by_sku=lost, listing_downtime_minutes=None))
    run = CapturedRun(scenario_id=config["id"], seed=seed, arm=arm, world_id=world_id,
                      delivery_timing="next-day", decisions=decisions, days=days)
    simulator_cost = Decimal(str(trace[-1]["cost"])).quantize(Decimal("0.01"))
    if score_run(run)["total_cost"] != simulator_cost:
        raise ValueError("Evaluator and simulator costs differ")
    return run


def simulate_seed(name, seed, *, review_model=None, model_name=None):
    config = scenario_config(name, "next-day")
    campaigns = {date.fromisoformat(day) for day in config["shop"]["campaigns"]}
    histories = {sku["id"]: [] for sku in config["skus"]}
    # One-day timing is disclosed at the start. The SKU cap must be asked for.
    replies = {sku: {"lead_time": 1} for sku in histories}
    command = ["node", str(ROOT / "backend/next_day_simulator.mjs")]
    with TemporaryDirectory() as folder, subprocess.Popen(command, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True, encoding="utf-8") as sim:
        def send(value):
            sim.stdin.write(json.dumps(value) + "\n")
            sim.stdin.flush()

        def receive():
            line = sim.stdout.readline()
            if not line:
                raise RuntimeError("Simulator exited before completing the run")
            return json.loads(line)

        try:
            arms = config["arms"] if review_model is not None else ["deterministic", "oracle"]
            send(dict(config=config, seed=seed, arms=arms))
            initial = receive()
            world = initial["world"]
            send(plan_oracle(config, world))
            runs = []
            reviews = {}
            def supplier(day, sku, quantity):
                send(dict(submit=quantity))
                return receive()

            while len(runs) < len(arms):
                msg = receive()
                if "trace" in msg:
                    arm = msg["arm"]
                    run = capture(config, seed, world, initial["worldId"], arm, msg["trace"])
                    if arm in reviews:
                        logged = reviews[arm].decisions
                        for accepted, decision in zip(run.decisions, logged, strict=True):
                            if (accepted.date, accepted.sku, accepted.orderQty, accepted.opening_receipts) != (
                                    decision.date, decision.sku, decision.orderQty, decision.opening_receipts):
                                raise ValueError("Agent and simulator disagree on the order or its receipt")
                        run.decisions = logged
                        run.history_scope = "sku"
                        run.review_model = model_name
                    runs.append(run)
                    continue
                if msg.get("arm") in ("control", "context"):
                    arm = msg["arm"]
                    if arm not in reviews:
                        reviews[arm] = CampaignReviews(config, seed, arm, review_model, Path(folder),
                                                       supplier, msg["authorized"])
                    send(reviews[arm].decide(msg))
                    continue
                sku = msg["sku"]
                previous = msg.get("previous")
                if previous:
                    histories[sku].append(SalesDay(date.fromisoformat(previous["date"]), previous["sold"],
                        not previous["paused"] and previous["available"] > previous["sold"]))
                state = StockState(msg["opening"], listing_paused=msg["paused"])
                action = decide(date.fromisoformat(msg["date"]), histories[sku], campaigns, state, replies[sku])
                if action.pauseListing != msg["paused"]:
                    raise ValueError("Simulator cannot apply this pause decision")
                if action.question == "supplier_cap":
                    replies[sku]["supplier_cap"] = config["seller"]["supplier_cap"][sku]
                send(action.orderQty)
        finally:
            sim.stdin.close()
        if sim.wait() != 0:
            raise RuntimeError("Simulator failed")
    return runs


def baseline_pair(name, seed):
    return simulate_seed(name, seed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New .json.gz bundle")
    args = parser.parse_args()
    if args.output.exists() or not args.output.name.endswith(".json.gz"):
        parser.error("Choose a new .json.gz file.")
    pairs = [(name, seed) for name in SCENARIOS for seed in scenario_config(name, "next-day")["seeds"]]
    pairs.remove((CAMPAIGN, 1))
    runs = []
    for name, seed in [(CAMPAIGN, 1), *pairs]:
        runs.extend(baseline_pair(name, seed))
        print(f"Verified {name}, seed {seed}", flush=True)
    suite = Suite(source="saved-run", scenario_revision=REVISION, delivery_timing="next-day", runs=runs)
    compare(suite)
    payload = gzip.compress(suite.model_dump_json().encode(), mtime=0)
    with args.output.open("xb") as output:
        output.write(payload)


if __name__ == "__main__":
    main()
