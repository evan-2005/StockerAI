"""Deterministic arm for a single SKU. Call decide at a decision point."""

from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from math import ceil

from estimator import DemandEstimate, SalesDay, estimate, learn_campaign_lift


@dataclass(frozen=True)
class StockState:
    """Listing stock at review time includes receipts already posted today.

    confirmed_inbound contains outstanding (arrival day, units) pairs only.
    stock_cancellation means an unresolved seller-visible stock-related cancellation.
    sellable_stock_confirmed means a receipt or correction since the risk arose.
    confirmed_sellable_units is the seller's total at review time after receipts
    and corrections. Supply None when the count is unavailable or out of date.
    """

    listing_stock: int
    listing_paused: bool = False
    stock_cancellation: bool = False
    sellable_stock_confirmed: bool = False
    confirmed_inbound: tuple[tuple[date, int], ...] = ()
    confirmed_sellable_units: int | None = None


@dataclass(frozen=True)
class Decision:
    orderQty: int
    pauseListing: bool
    question: str | None
    reason: str
    unchecked_cap: bool = False
    unknown_campaign_lift: bool = False
    records: list = field(default_factory=list)
    unknown_sellable_stock: bool = False


def decide(
    day: date,
    history: Sequence[SalesDay],
    campaigns: Collection[date],
    stock: StockState,
    seller_replies: Mapping[str, int | None],
    *,
    at_close: bool = False,
    demand_estimate: DemandEstimate | None = None,
    safety_stock_units: int = 0,
) -> Decision:
    """Use one SKU's observed history and disclosed replies. None is an explicit unknown.

    A confirmed arrival on decision day is scheduled for opening. A missed
    delivery must be removed from outstanding confirmations by the simulator.
    At close, today's sales are complete and the first projected sales are
    tomorrow's. Ordering lead time is still measured from today's date.
    pauseListing is the desired listing pause state.
    """
    start_offset = 1 if at_close else 0
    first_selling_day = day + timedelta(days=start_offset)
    inbound = Counter()
    for arrival, units in stock.confirmed_inbound:
        inbound[arrival] += units

    count = stock.confirmed_sellable_units
    has_sellable_units = count > 0 if count is not None else stock.sellable_stock_confirmed
    if stock.listing_paused:
        pause = not has_sellable_units
    else:
        unresolved_risk = stock.stock_cancellation and not has_sellable_units and inbound[first_selling_day] == 0
        pause = stock.listing_stock > 0 and (count == 0 or unresolved_risk)

    lead = seller_replies.get("lead_time")
    question = next((key for key in ("lead_time", "supplier_cap") if key not in seller_replies), None)
    if count is None and stock.stock_cancellation:
        return Decision(0, pause, question, "unknown sellable stock", unknown_sellable_stock=True)
    if lead is None:
        return Decision(0, pause, question, "unknown lead time")
    if question:
        return Decision(0, pause, question, "awaiting supplier cap")
    cap = seller_replies["supplier_cap"]
    demand = demand_estimate or estimate(history, first_selling_day, campaigns)
    if demand.daily_mean is None and not safety_stock_units:
        return Decision(0, pause, None, "insufficient demand evidence", unchecked_cap=cap is None)

    lift = learn_campaign_lift(history, first_selling_day, campaigns)
    projected = stock.listing_stock if count is None else count
    needed = 0
    unknown_lift = False
    for offset in range(start_offset, 2 * lead):
        selling_day = day + timedelta(days=offset)
        campaign = selling_day in campaigns
        unknown_lift |= campaign and lift is None
        projected += inbound[selling_day]
        projected -= demand.expected_units(campaign=campaign, lift=lift) or 0
        if offset < lead:
            # Sales lost before arrival cannot become backorders.
            projected = max(0, projected)
        else:
            # The order must cover the largest shortfall before any later receipts.
            needed = max(needed, safety_stock_units - projected)

    quantity = ceil(needed)
    if cap is not None:
        quantity = min(quantity, cap)
    reason = "lead-time coverage"
    if safety_stock_units:
        reason = "forecast plus safety stock" if demand.daily_mean is not None else "safety stock only"
    return Decision(quantity, pause, None, reason, cap is None, unknown_lift)

def apply_supplier_minimum(decision: Decision, minimum: int, *, expected_demand: Fraction,
                           closing_stock: int, unit_margin: Decimal,
                           holding_cost: Decimal, order_fee: Decimal) -> Decision:
    """Compare tomorrow's profit if the minimum arrives versus skipping the order.

    Both options keep the pause rule and sell only available units. A receipt reopens
    a paused listing before buyers arrive. A tie leaves the purchase unsubmitted.
    """
    if not 0 < decision.orderQty < minimum:
        return decision
    sales_with_order = min(expected_demand, closing_stock + minimum)
    sales_without_order = 0 if decision.pauseListing else min(expected_demand, closing_stock)
    gained_sales = sales_with_order - sales_without_order
    additional_holding = minimum - gained_sales
    profit_change = (gained_sales * Fraction(unit_margin)
                     - additional_holding * Fraction(holding_cost) - Fraction(order_fee))
    buy = profit_change > 0
    return replace(decision, orderQty=minimum if buy else 0,
                   reason="buy disclosed minimum" if buy else "skip unprofitable minimum")
