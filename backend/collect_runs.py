"""Collect fresh runs from an explicit producer, or rebuild the handoff fixture."""

import argparse
import copy
import gzip
import importlib
import json
from datetime import date, timedelta
from pathlib import Path

from .comparison import CAMPAIGN, REVISION, ROOT, SCENARIOS, CapturedRun, Suite, compare
from .replay import SAMPLE as REPLAY_FIXTURE


def fixture_run(config, seed, arm):
    """Synthetic daily outcomes for score/replay acceptance tests, not model output."""
    scenario = config["id"]
    arm_index = config["arms"].index(arm)
    target = {
        "control": [130, 120, 110, 140, 120],
        "context": [100, 120, 120, 100, 100],
        "deterministic": [110, 125, 105, 115, 100],
        "oracle": [100, 100, 90, 110, 95],
    }[arm][seed - 1]
    if scenario == SCENARIOS[0]:
        target = 100
    elif scenario == SCENARIOS[2] and arm == "context":
        target += 60

    start, end = (date.fromisoformat(config["horizon"][key]) for key in ("start", "end"))
    days = []
    for offset in range((end - start).days + 1):
        day = start + timedelta(days=offset)
        if scenario == SCENARIOS[2] and seed == 5 and arm == "control" and offset == 7:
            continue
        days.append(dict(date=day.isoformat(), total_orders=10,
                         non_fulfilled_orders=1 if scenario == CAMPAIGN and seed == 5
                         and arm == "context" and offset < 7 else 0,
                         restock_orders=target // 20 if offset == 0 else 0,
                         closing_stock_units=(target % 20) * 20 if offset == 0 else 0,
                         lost_units_by_sku={}, listing_downtime_minutes=0))

    entries = json.loads(REPLAY_FIXTURE.read_bytes())["decisions"]
    opening = next(d for d in entries if d["seed"] == seed and d["arm"] == arm)
    history, decisions = [], []
    for day in ("2026-09-09", "2026-12-02"):
        final = day == "2026-12-02" and scenario == CAMPAIGN
        qty = opening["orderQty"] if final else seed + arm_index
        observation = dict(units_sold=seed, listing_stock_start=12, listing_paused=False)
        view = None
        if arm in ("control", "context"):
            view = dict(**observation, history=list(history),
                        available_records=opening["available_records"] if final else [])
        decisions.append(dict(date=day, sku="C", orderQty=qty, model_input=view,
                              cited_records=opening["cited_records"] if final else []))
        history.append(dict(date=day, sku="C", arm=arm, orderQty=qty, **observation))
    return dict(scenario_id=scenario, arm=arm, seed=seed, days=days, decisions=decisions,
                world_id=f"fixture/{scenario}/{seed}")


def scenario_config(name, delivery_timing):
    config = json.loads((ROOT / "scenarios" / f"{name}.json").read_bytes())
    if delivery_timing == "next-day":
        for sku in config["skus"]:
            sku["lead_time_days"] = 1
    return config


def collect(producer, source, delivery_timing="registered", *, scenario=None, seed=None):
    if (scenario is None) != (seed is None):
        raise ValueError("Select a scenario and seed together.")
    runs = []
    for name in (SCENARIOS if scenario is None else (scenario,)):
        config = scenario_config(name, delivery_timing)
        if seed is not None and seed not in config["seeds"]:
            raise ValueError(f"Seed {seed} is not registered for {name}.")
        for run_seed in (config["seeds"] if seed is None else (seed,)):
            for arm in config["arms"]:
                run = CapturedRun.model_validate(producer(copy.deepcopy(config), run_seed, arm))
                if (run.scenario_id, run.seed, run.arm) != (name, run_seed, arm):
                    raise ValueError(f"Runner returned the wrong run for {name}/{run_seed}/{arm}.")
                runs.append(run)
    suite = Suite(source=source, scenario_revision=REVISION, delivery_timing=delivery_timing, runs=runs)
    compare(suite)
    return suite


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--fixture", action="store_true")
    mode.add_argument("--runner", metavar="MODULE:FUNCTION", help="Team's simulator runner")
    mode.add_argument("--campaign-model", metavar="offline|MODEL_ID",
                      help="Run all four arms in the team's next-day simulator")
    parser.add_argument("--delivery-timing", choices=["registered", "next-day"])
    parser.add_argument("--scenario", choices=SCENARIOS, help="Collect one registered scenario and seed")
    parser.add_argument("--seed", type=int, help="Registered seed for --scenario")
    parser.add_argument("--output", type=Path, required=True, help="New .json or .json.gz file")
    args = parser.parse_args()
    if args.delivery_timing is None:
        args.delivery_timing = "next-day" if args.campaign_model else "registered"
    if args.output.exists():
        parser.error("Choose a new output file to preserve existing captures.")
    if (args.scenario is None) != (args.seed is None):
        parser.error("Pass --scenario and --seed together.")
    if args.scenario and args.seed not in scenario_config(args.scenario, args.delivery_timing)["seeds"]:
        parser.error(f"Seed {args.seed} is not registered for {args.scenario}.")
    producer = fixture_run
    if args.runner:
        module, separator, function = args.runner.partition(":")
        if not separator:
            parser.error("Specify the runner as MODULE:FUNCTION.")
        producer = getattr(importlib.import_module(module), function)
    if args.fixture and args.delivery_timing != "registered":
        parser.error("The synthetic fixture uses registered timing.")
    if args.campaign_model:
        from .next_day_baselines import simulate_seed
        from .review_model import propose_review
        if args.delivery_timing != "next-day":
            parser.error("The closing review requires next-day delivery.")
        model, label = propose_review, "offline fixture model"
        if args.campaign_model != "offline":
            from .ilmu_review import IlmuReviewModel
            model, label = IlmuReviewModel(args.campaign_model), f"ILMU Chat Completions {args.campaign_model}"
        runs = []
        for scenario in ([args.scenario] if args.scenario else SCENARIOS):
            seeds = [args.seed] if args.seed is not None else scenario_config(scenario, "next-day")["seeds"]
            for seed in seeds:
                runs.extend(simulate_seed(scenario, seed, review_model=model, model_name=label))
                print(f"Captured {scenario}, seed {seed} with {label}", flush=True)
        suite = Suite(source="saved-run", scenario_revision=REVISION, delivery_timing="next-day", runs=runs)
        report = compare(suite)
        for scenario in report["scenarios"]:
            for row in scenario["seeds"]:
                for score in row["arms"].values():
                    if score["issues"] and score["issues"] != ["Entire run missing"]:
                        raise ValueError(f"Invalid decision capture: {score['issues']}")
    else:
        suite = collect(producer, "fixture" if args.fixture else "saved-run", args.delivery_timing,
                        scenario=args.scenario, seed=args.seed)
    payload = suite.model_dump_json().encode()
    if args.output.suffix == ".gz":
        payload = gzip.compress(payload, mtime=0)
    with args.output.open("xb") as stream:
        stream.write(payload)
    print(f"Saved {len(suite.runs)} {suite.source} runs to {args.output}")


if __name__ == "__main__":
    main()
