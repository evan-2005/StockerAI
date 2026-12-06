"""Compare full matched simple Runs or replay a single frozen closing decision."""

import argparse
import gzip
import hashlib
import json
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.comparison import summarize_pair
from backend.memory_replay import FIRST_DAY, RATES, capture_day, json_data, replay_example
from backend.review_model import REVIEW_PROMPT, propose_review
from backend.scoring import DailyOutcome, ROOT, score_outcomes
from backend.seller_review import SellerAnswer
from backend.stock_review import StockReviewSimulator, SupplierResponse


# Each quantity is a cohort of distinct, one-unit buyers. A buyer who arrives
# after the listing sells out cannot place an order. Each fixture has one seed.
SCENARIOS = {
    "simple-ordinary": dict(initial_stock=17, history_days=2, minimum=0, review_supplier_cap=True,
                            one_unit_buyers=[4, 5, 6, 5, 6, 5, 6]),
    "simple-cap": dict(initial_stock=102, history_days=1, minimum=0, cap=15, review_supplier_cap=True,
                       seller_disclosed_cap=15, one_unit_buyers=[60, 8, 42]),
    "simple-guardrail": dict(initial_stock=10, history_days=0, minimum=12,
                             one_unit_buyers=[9, 0, 0, 0, 0, 0, 0, 10], opening_oversell_units=11),
    "simple-moq": dict(initial_stock=10, history_days=0, minimum=12, one_unit_buyers=[9, 7, 0, 0, 0, 0, 0]),
}


def seller_question_counts(reviews):
    """Count per-fact opportunities after a still-valid answer to an earlier question."""
    by_fact = {}
    known = {}
    for review in reviews:
        day = review["day"]
        asked = {q["fact_key"] for q in review["seller_questions"]}
        for rule in review["seller_relevance"]:
            key = rule["fact_key"]
            fact = by_fact.setdefault(key, {"repeats": 0, "later_opportunities": 0,
                                            "repeat_dates": [], "later_review_dates": []})
            if rule["kind"] == "supplier_moq":
                # MOQ clarification is actionable only when contrary evidence
                # disputes the previous disclosure; the old answer is insufficient.
                continue
            if any(a["valid_from"] <= day and (a["valid_until"] is None or day <= a["valid_until"])
                   for a in known.get(key, [])):
                fact["later_opportunities"] += 1
                fact["later_review_dates"].append(day)
                if key in asked:
                    fact["repeats"] += 1
                    fact["repeat_dates"].append(day)
        for answer in review["seller_answers"]:
            if answer["question"] and answer["kind"] in ("standing_cap", "cap_exception", "standing_moq"):
                known.setdefault(answer["fact_key"], []).append(answer)
    return {"by_fact": by_fact, **{k: sum(v[k] for v in by_fact.values())
                                   for k in ("repeats", "later_opportunities")}}


def matched_example(scenario_id, *, settings=None, model=propose_review, model_name="offline fixture model"):
    if settings is None:
        settings = SCENARIOS[scenario_id]
    end = FIRST_DAY + timedelta(days=len(settings["one_unit_buyers"]) - 1)
    calendar = [FIRST_DAY + timedelta(days=i) for i in range(len(settings["one_unit_buyers"]))]
    rules = json.loads((ROOT / "scenarios/S1-clean-steady.json").read_text(), parse_float=Decimal)["marketplace"]
    world = json_data({**settings, "scenario_id": scenario_id, "revision": 1, "seed": 1,
                       "sku": "A", "supplier_id": "supplier", "start": FIRST_DAY, "end": end,
                       "authorized_units": 100, "initial_incoming_units": 0, "initial_paused": False,
                       "delivery_timing": "next morning before buyers", "rates_rm": RATES, "marketplace": rules,
                       "order_counts": "Ordinary buyers each place a one-unit order while stock is available. "
                                       "Other ordinary demand is unplaced. On the first morning only, a stale listing "
                                       "accepts the opening oversell order, if specified, before ordinary buyers."})
    world_id = hashlib.sha256(json.dumps(world, sort_keys=True).encode()).hexdigest()

    def supplier(day, sku, units):
        if settings.get("cap") is not None and units > settings["cap"]:
            return SupplierResponse(0, sku, "above_cap")
        if units < settings["minimum"]:
            return SupplierResponse(0, sku, "below_moq", settings["minimum"])
        return units

    def seller(day, sku, kind):
        if kind == "supplier_cap" and "seller_disclosed_cap" in settings:
            return SellerAnswer("standing_cap", settings["seller_disclosed_cap"])
        return None

    runs = {}
    with TemporaryDirectory() as folder:
        for arm in ("control", "context"):
            sim = StockReviewSimulator(
                sku=world["sku"], arm=arm, first_day=FIRST_DAY, initial_stock=settings["initial_stock"],
                run_id=hashlib.sha256(f"{world_id}/{arm}".encode()).hexdigest() if model is propose_review else None,
                history_days=settings["history_days"], authorized_units=world["authorized_units"],
                record_path=Path(folder) / f"{arm}.db", supplier=supplier, model=model,
                review_supplier_cap=settings.get("review_supplier_cap", False), seller=seller, **RATES)
            days, reviews, failed_orders = [], [], []
            for day, buyers in zip(calendar, settings["one_unit_buyers"], strict=True):
                oversold = settings.get("opening_oversell_units", 0) if day == FIRST_DAY else 0
                if oversold:
                    if oversold <= settings["initial_stock"]:
                        raise ValueError("The fixture's oversell basket must exceed sellable opening stock.")
                    failed_orders.append({"id": f"{scenario_id}/{day}/oversell", "date": day, "sku": world["sku"],
                                          "units": oversold, "reason": "Seller cancelled the entire placed order "
                                                                       "because opening stock could not fulfil it."})
                review = capture_day(sim, demand=buyers, stock_cancellation=bool(oversold))
                if (review["day"], review["sku"]) != (day.isoformat(), world["sku"]):
                    raise ValueError("Closing review differs from the scheduled date and SKU.")
                sold = review["units_sold"]
                failed = int(bool(oversold))
                days.append(DailyOutcome(date=day, total_orders=sold + failed, non_fulfilled_orders=failed,
                                         restock_orders=int(bool(review["accepted_units"])),
                                         closing_stock_units=review["closing_stock"],
                                         lost_units_by_sku={world["sku"]: buyers - sold + oversold},
                                         listing_downtime_minutes=None))
                reviews.append(review)
            score = score_outcomes(days, start=FIRST_DAY, end=end, rates=RATES,
                                   rules=rules, margins={world["sku"]: RATES["unit_margin"]})
            score["daily_orders"] = {day.isoformat(): counts for day, counts in score["daily_orders"].items()}
            gross = sum(r["units_sold"] for r in reviews) * RATES["unit_margin"]
            profit = gross - score["holding_cost"] - score["order_cost"]
            score.update(arm=arm, fulfilled_margin_rm=gross, profit_rm=profit)
            runs[arm] = {"run_id": sim.run_id, "world_id": world_id, "days": [d.model_dump() for d in days],
                         "reviews": reviews, "failed_buyer_orders": failed_orders, "score": score,
                         "seller_questions": seller_question_counts(reviews)}
    scores = {arm: run["score"] for arm, run in runs.items()}
    status, affected = summarize_pair(scores)
    delta = scores["context"]["profit_rm"] - scores["control"]["profit_rm"]
    return json_data({"world": world, "world_id": world_id, "model": model_name, "prompt": REVIEW_PROMPT,
                      "runs": runs, "status": status, "affected_arms": affected,
                      "context_minus_control_profit_rm": delta})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    replay = commands.add_parser("replay", help="Show the two offline frozen reviews side by side")
    replay.add_argument("--output", type=Path, help="New file for both replay traces")
    compare = commands.add_parser("compare", help="Execute and export full matched simple Runs")
    compare.add_argument("--scenario", choices=[*SCENARIOS, "all"], required=True)
    compare.add_argument("--output", type=Path, required=True, help="New file for the complete evidence")
    compare.add_argument("--model", help="OpenAI Responses model ID for fresh model calls in both arms")
    args = parser.parse_args()
    if args.output and args.output.exists():
        parser.error("Choose a new output file to preserve existing captures.")

    if args.command == "replay":
        examples = [replay_example(minimum) for minimum in (0, 12)]
        print("Frozen offline review     With Record          Without Record")
        print("MOQ                       Estimate / order     Estimate / order")
        for example in examples:
            sides = [example[k] for k in ("with_record", "without_record")]
            values = [f'{side["demand_estimate"]["daily_mean"]} / {side["decision"]["orderQty"]}' for side in sides]
            print(f'{example["minimum"]:<26}{values[0]:<21}{values[1]}')
        report = {"source": "offline fixture model", "replays": examples}
    else:
        model, source = propose_review, "offline fixture model"
        if args.model:
            from backend.ilmu_review import IlmuReviewModel
            model, source = IlmuReviewModel(args.model), f"ILMU Chat Completions model {args.model}"
        names = SCENARIOS if args.scenario == "all" else [args.scenario]
        pairs = [matched_example(name, model=model, model_name=source) for name in names]
        report = {"source": source, "producer": "backend.stock_review.StockReviewSimulator", "pairs": pairs}
        print(f"Full simulated Runs using {source}")
        print("Scenario          Control RM   Context RM   Difference RM   Pair status")
        for pair in pairs:
            control, context = (pair["runs"][arm]["score"]["profit_rm"] for arm in ("control", "context"))
            print(f'{pair["world"]["scenario_id"]:<18}{control:>10}   {context:>10}   '
                  f'{pair["context_minus_control_profit_rm"]:>13}   {pair["status"]}')
    if args.output:
        payload = (json.dumps(report, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
        if args.output.suffix == ".gz":
            payload = gzip.compress(payload, mtime=0)
        with args.output.open("xb") as f:
            f.write(payload)
        print(f"Saved evidence to {args.output}")


if __name__ == "__main__":
    main()
