"""Evaluate a saved run from the simulator's daily shop-wide outcomes."""

import json
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "backend" / "fixtures" / "test-6.json"
Count = Annotated[int, Field(strict=True, ge=0)]


class DailyOutcome(BaseModel):
    date: date
    total_orders: Count | None = None
    non_fulfilled_orders: Count | None = None
    restock_orders: Count
    closing_stock_units: Count
    lost_units_by_sku: dict[str, Count]
    listing_downtime_minutes: Count | None

    @model_validator(mode="after")
    def check_order_counts(self):
        if self.total_orders is not None and self.non_fulfilled_orders is not None:
            if self.non_fulfilled_orders > self.total_orders:
                raise ValueError("Non-fulfilled orders exceed total orders.")
        return self


class SavedRun(BaseModel):
    scenario_id: Literal["S1-clean-steady", "S3-campaign-transfer", "S5-regime-break", "test-6"]
    arm: Literal["control", "context", "deterministic", "oracle"]
    seed: Count
    days: list[DailyOutcome]


def score_window(dates, days, missing, rules):
    row = dict(ending=dates[-1], orders=None, non_fulfilled=None, nfr=None, points=None)
    if len(dates) < rules["nfr_window_days"]:
        return row | {"status": "Awaiting full window"}
    if missing.intersection(dates):
        return row | {"status": "Incomplete"}

    total = sum(days[d].total_orders for d in dates)
    failed = sum(days[d].non_fulfilled_orders for d in dates)
    row.update(orders=total, non_fulfilled=failed)
    if total == 0:
        return row | {"status": "N/A — no orders"}

    # Compare raw counts against decimal thresholds before rounding for display.
    points = 0
    for tier in rules["penalty_points"]:
        upper = tier["non_fulfilled_max"]
        if failed < tier["non_fulfilled_min"] or (upper is not None and failed > upper):
            continue
        if failed >= total * tier["nfr_min"]:
            points = max(points, tier["points"])
    status = "Breach" if failed >= total * rules["nfr_cap"] else "Within limit"
    return row | {"status": status, "nfr": failed / total, "points": points}


def score_run(run: SavedRun) -> dict:
    source = "S1-clean-steady" if run.scenario_id == "test-6" else run.scenario_id
    config = json.loads((ROOT / "scenarios" / f"{source}.json").read_text(), parse_float=Decimal)
    start = date.fromisoformat(config["horizon"]["start"])
    end = start + timedelta(days=7) if run.scenario_id == "test-6" else date.fromisoformat(config["horizon"]["end"])
    rules = config["marketplace"]
    rates = config["cost_model"]
    margins = {sku["id"]: sku["margin_per_unit"] for sku in config["skus"]}
    totals = score_outcomes(run.days, start=start, end=end, rules=rules, rates=rates, margins=margins)
    return dict(scenario_id=run.scenario_id, arm=run.arm, seed=run.seed, **totals)


def score_outcomes(outcomes, *, start, end, rules, rates, margins):
    """Score daily shop-wide evidence against its actual horizon and scenario economics."""
    days = {}
    order_cost = holding_cost = lost_margin = Decimal(0)
    downtime = 0
    for day in outcomes:
        if day.date in days or not start <= day.date <= end:
            raise ValueError(f"Duplicate or out-of-horizon date: {day.date}")
        if day.lost_units_by_sku.keys() - margins.keys():
            raise ValueError(f"Unknown SKU in lost units on {day.date}")
        days[day.date] = day
        order_cost += day.restock_orders * rates["order_fixed_cost"]
        holding_cost += day.closing_stock_units * rates["holding_cost_per_unit_day"]
        lost_margin += sum(margins[sku] * units for sku, units in day.lost_units_by_sku.items())
        if day.listing_downtime_minutes is None:
            downtime = None
        elif downtime is not None:
            downtime += day.listing_downtime_minutes

    calendar = [start + timedelta(days=n) for n in range((end - start).days + 1)]
    all_days_recorded = len(days) == len(calendar)
    missing = {
        d for d in calendar
        if d not in days or days[d].total_orders is None or days[d].non_fulfilled_orders is None
    }
    size = rules["nfr_window_days"]
    windows = [
        score_window(calendar[max(0, stop - size):stop], days, missing, rules)
        for stop in range(1, len(calendar) + 1)
    ]
    scored = (row for row in windows if row["points"] is not None)
    # Windows are chronological, so max keeps the first occurrence of a tie.
    peak = max(scored, key=lambda row: row["points"], default=None)
    known_breach = any(row["status"] == "Breach" for row in windows)
    status = "Breach" if known_breach else "Eligible"

    return dict(
        start=start, end=end,
        status="Incomplete" if missing else status, known_breach=known_breach,
        missing_dates=sorted(missing), partial_costs=not all_days_recorded,
        daily_orders={
            d: {"total_orders": day.total_orders, "non_fulfilled_orders": day.non_fulfilled_orders}
            for d, day in days.items()
            if day.total_orders is not None or day.non_fulfilled_orders is not None
        },
        order_cost=order_cost, holding_cost=holding_cost, lost_margin=lost_margin,
        total_cost=order_cost + holding_cost + lost_margin,
        downtime_minutes=downtime if all_days_recorded else None,
        peak={"points": peak["points"], "ending": peak["ending"]} if peak else None,
        windows=windows,
    )
