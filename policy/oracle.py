"""Perfect-foresight supplier orders for the registered Stage 1 simulator."""

import argparse
import json
import sys
from collections import deque
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path


def _sen(ringgit):
    value = Decimal(str(ringgit)) * 100
    if value < 0 or value != value.to_integral_value():
        raise ValueError("Registered costs must be nonnegative whole sen")
    return int(value)


def _plan_sku(demand, can_order, initial, lead, cap, margin, holding, fee):
    """Return order quantities by placement day. All costs are in sen."""
    # Surplus initial stock must be carried. Buying beyond all sellable
    # demand can never improve cost, so this bounds every useful stock level.
    bound = max(initial, sum(demand))
    future = [0] * (bound + 1)
    arrivals = {}
    for day in reversed(range(len(demand))):
        # Cost of entering the selling day with x units, including any receipt.
        needed = demand[day]
        cost = [
            (needed - x) * margin + future[0] if x < needed
            else (x - needed) * holding + future[x - needed]
            for x in range(bound + 1)
        ]
        order_day = day - lead
        if order_day < 0 or not can_order[order_day] or cap == 0:
            future = cost
            continue

        # For starting stock s, compare no delivery with paying one fee
        # to reach the cheapest stock level in [s + 1, s + cap].
        future = cost.copy()
        quantities = [0] * (bound + 1)
        candidates = deque()
        for stock in reversed(range(bound)):
            while candidates and candidates[0] > stock + cap:
                candidates.popleft()
            while candidates and cost[candidates[-1]] >= cost[stock + 1]:
                candidates.pop()
            candidates.append(stock + 1)
            target = candidates[0]
            if fee + cost[target] < cost[stock]:
                future[stock] = fee + cost[target]
                quantities[stock] = target - stock
        arrivals[day] = quantities

    orders = [0] * len(demand)
    stock = initial
    for day, needed in enumerate(demand):
        if day in arrivals:
            quantity = arrivals[day][stock]
            orders[day - lead] = quantity
            stock += quantity
        stock = max(0, stock - needed)
    return orders


def plan_oracle(scenario, world, decision_points=None):
    """Plan on a full makeWorld result. Points are (ISO date, SKU ID) pairs.

    Defaults to the simulator's daily decisions and default order guardrails
    for the registered scenarios. Output rows match the collector decision log.
    """
    first = date.fromisoformat(scenario["horizon"]["start"])
    last = date.fromisoformat(scenario["horizon"]["end"])
    dates = [(first + timedelta(days=i)).isoformat() for i in range((last - first).days + 1)]
    skus = scenario["skus"]
    if [day["date"] for day in world] != dates:
        raise ValueError("World dates must match the complete scenario horizon in order")
    if any(len(day["items"]) != len(skus) for day in world):
        raise ValueError("Each world day must contain every SKU in scenario order")
    points = {(day, sku["id"]) for day in dates for sku in skus}
    if decision_points is not None:
        selected = set(decision_points)
        if not selected <= points:
            raise ValueError("Decision point outside the registered dates or SKUs")
        points = selected

    holding = _sen(scenario["cost_model"]["holding_cost_per_unit_day"])
    fee = _sen(scenario["cost_model"]["order_fixed_cost"])
    by_sku = {}
    for index, sku in enumerate(skus):
        sku_id = sku["id"]
        items = [day["items"][index] for day in world]
        if any(type(item["demand"]) is not int or item["demand"] < 0
               or type(item["paused"]) is not bool for item in items):
            raise ValueError("World items require nonnegative integer demand and a boolean pause")
        # All demand on forced closures is lost regardless of the policy.
        # Removing that constant from optimization preserves the optimum.
        demand = [0 if item["paused"] else item["demand"] for item in items]
        can_order = [(day, sku_id) in points and not item["paused"]
                     for day, item in zip(dates, items)]
        by_sku[sku_id] = _plan_sku(demand, can_order, sku["initial_stock"],
                                    sku["lead_time_days"], scenario["seller"]["supplier_cap"][sku_id],
                                    _sen(sku["margin_per_unit"]), holding, fee)

    return [{"date": day, "sku": sku_id, "orderQty": quantities[i],
             "model_input": None, "cited_records": []}
            for i, day in enumerate(dates)
            for sku_id, quantities in by_sku.items() if (day, sku_id) in points]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Read a simulator world as JSON from stdin and emit oracle decisions.")
    parser.add_argument("--scenario", type=Path, required=True)
    args = parser.parse_args()
    json.dump(plan_oracle(json.loads(args.scenario.read_text(encoding="utf-8")), json.load(sys.stdin)), sys.stdout)
    print()
