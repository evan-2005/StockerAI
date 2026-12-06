"""A one-SKU simulator fixture with a review at close and next-morning delivery."""

import json
from collections.abc import Callable
from copy import deepcopy
from dataclasses import asdict, dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from math import ceil
from pathlib import Path
from uuid import uuid4

from backend.adaptive_demand import AdaptiveDemand
from backend.ordinary_demand import demand_records_from_review, ordinary_demand_inputs, propose_revision
from backend.restock_terms import RestockTerms
from backend.review_model import (REVIEW_PROMPT, ReviewModel, disclosed_minimum, propose_review,
                                  validate_proposal, validated_moq_record)
from backend.review_records import RecordStore, scoped_id
from backend.seller_review import (SellerAnswer, applicable_cap, known_minimum, moq_units,
                                   relevant_rules, seller_event, validated_challenge, validated_seller_record)

from estimator import DemandEstimate
from policy import Decision, StockState, apply_supplier_minimum, decide


def supplier_order(decision, minimum, cap, economics):
    if cap is not None:
        decision = replace(decision, orderQty=min(decision.orderQty, cap), unchecked_cap=False)
    if minimum is None or decision.orderQty == 0:
        return decision
    if cap is not None and minimum > cap:
        return replace(decision, orderQty=0, reason="supplier minimum exceeds supplier cap")
    return apply_supplier_minimum(decision, minimum, **economics)


@dataclass(frozen=True)
class SupplierResponse:
    accepted_units: int
    sku: str | None = None
    reason: str | None = None
    minimum: int | None = None
    before_cutoff: bool = True


@dataclass(frozen=True)
class Submission:
    submitted_units: int
    response: SupplierResponse


@dataclass(frozen=True)
class ClosingReview:
    day: date
    sku: str
    delivered_units: int
    units_sold: int
    closing_stock: int
    holding_cost: Decimal
    decision: Decision
    submitted_units: int | None
    accepted_units: int | None
    restock_fee: Decimal
    attempts: tuple[Submission, ...] = ()
    observation: dict | None = None
    records_supplied: tuple[dict, ...] = ()
    cited_records: tuple[str, ...] = ()
    records_written: tuple[dict, ...] = ()
    discarded_proposals: tuple[str, ...] = ()
    demand_estimate: DemandEstimate | None = None
    demand_evidence: tuple[dict, ...] = ()
    seller_questions: tuple[dict, ...] = ()
    seller_answers: tuple[dict, ...] = ()
    seller_relevance: tuple[dict, ...] = ()
    demand_reassessment: dict | None = None


class StockReviewSimulator:
    """Review one SKU with a one-day lead time. An explicit None authorizes any order size in the simulation.

    The supplier returns the whole units accepted from a submission, or zero for
    rejection. A proposal outside permission never reaches the supplier.
    """

    def __init__(self, *, sku: str, first_day: date, initial_stock: int, authorized_units: int | None,
                 supplier: Callable[[date, str, int], int | SupplierResponse], holding_cost_per_unit_day: Decimal,
                 order_fixed_cost: Decimal, supplier_id: str = "supplier",
                 unit_margin: Decimal = Decimal("1"), arm: str = "control",
                 run_id: str | None = None, record_path: str | Path = "runs/stock-review.sqlite3",
                 history_days: int = 14, model: ReviewModel = propose_review,
                 review_supplier_cap: bool = False, safety_stock_units: int = 0, sellout_growth_percent: int = 0,
                 restock_terms: RestockTerms | None = None, adaptive_demand: AdaptiveDemand | None = None,
                 seller: Callable[[date, str, str], SellerAnswer | None] | None = None):
        if arm not in ("control", "context") or history_days < 0:
            raise ValueError("Use a control or context arm and a nonnegative history allowance.")
        self.run_id = str(uuid4()) if run_id is None else run_id
        self.store = RecordStore(record_path) if arm == "context" else None
        self.history_days = history_days
        self.model = model
        self.safety_stock_units = safety_stock_units
        self.sellout_growth_percent = sellout_growth_percent
        self.adaptive_demand = adaptive_demand
        self.restock_terms = restock_terms
        self.cash = restock_terms.opening_cash if restock_terms else None
        self.review_supplier_cap = review_supplier_cap
        self.seller = seller
        self.sku = sku
        self.day = first_day
        self.stock = initial_stock
        self.authorized_units = authorized_units
        self.unit_margin = unit_margin
        self.supplier_id = supplier_id
        self.supplier = supplier
        self.holding_cost_per_unit_day = holding_cost_per_unit_day
        self.order_fixed_cost = order_fixed_cost
        self._incoming = 0
        self._paused = False
        self._awaiting_stock_count = False
        self._episodes: list[dict] = []

    def run_day(self, *, demand: int, stock_cancellation: bool = False,
                seller_notice: SellerAnswer | None = None,
                confirmed_sellable_units: int | None = None) -> ClosingReview:
        """Post yesterday's receipt before selling, then review today's closing stock."""
        delivered = self._incoming
        opening_stock = self.stock + delivered
        paused = self._paused and delivered == 0
        sold = 0 if paused else min(opening_stock, demand)
        return self.review_close(opening_stock=opening_stock, sold=sold, paused=paused,
                                 stock_cancellation=stock_cancellation, seller_notice=seller_notice,
                                 confirmed_sellable_units=confirmed_sellable_units)

    def review_close(self, *, opening_stock, sold, paused, stock_cancellation=False,
                     seller_notice=None, confirmed_sellable_units=None, campaign_dates=None):
        """Review observed sales when another simulator owns the stock and listing."""
        if confirmed_sellable_units is not None and (
                type(confirmed_sellable_units) is not int or confirmed_sellable_units < 0):
            raise ValueError("A confirmed closing stock count must be a nonnegative whole number.")
        if not 0 <= sold <= opening_stock or (paused and sold):
            raise ValueError("Sales must match the visible opening stock and listing state.")
        delivered = self._incoming
        listing_stock = opening_stock - sold
        closing_stock = listing_stock if confirmed_sellable_units is None else confirmed_sellable_units
        holding_cost = closing_stock * self.holding_cost_per_unit_day
        stock_risk = stock_cancellation or self._awaiting_stock_count
        available = not paused and min(listing_stock, closing_stock) > 0 and not stock_risk
        stock = StockState(listing_stock, listing_paused=paused,
                           stock_cancellation=stock_risk,
                           sellable_stock_confirmed=delivered > 0 and not stock_risk,
                           confirmed_sellable_units=confirmed_sellable_units)
        day = self.day.isoformat()
        prefix = scoped_id(self.run_id, self.supplier_id, self.sku, day)
        visible = {"id": f"{prefix}/sales", "run_id": self.run_id, "sku": self.sku, "day": day,
                   "opening_stock": opening_stock, "delivered_units": delivered, "units_sold": sold,
                   "closing_stock": closing_stock, "listing_paused": paused,
                   "demand_type": "exact" if available else "lower_bound" if sold else "unknown",
                   "stock_cancellation": stock_cancellation, "available_all_day": available}
        if confirmed_sellable_units is not None:
            visible["confirmed_sellable_units"] = confirmed_sellable_units
        recent = self._episodes[-self.history_days:] if self.history_days else []
        records = self.store.applicable(self.run_id, self.supplier_id, self.sku, self.day) if self.store else []
        context = {"phase": "review", "run_id": self.run_id, "supplier_id": self.supplier_id,
                   "sku": self.sku, "day": day, "observation": visible, "episodes": recent,
                   "records": records,
                   "authorized_units": self.authorized_units, "unit_margin": str(self.unit_margin),
                   "holding_cost_per_unit_day": str(self.holding_cost_per_unit_day),
                   "order_fixed_cost": str(self.order_fixed_cost)}
        if campaign_dates is not None:
            context.update(lead_time_days=1, campaign_dates=[d.isoformat() for d in campaign_dates])
        discarded, questions, answers = [], [], []
        pending = []
        reassessment = None
        demand_record = next((r for r in records if r["kind"] == "ordinary_demand"), None)
        candidate = propose_revision(demand_record, context) if demand_record else None
        revision_citations = []
        if candidate:
            revision_context = {**context, "phase": "demand_revision"}
            output = self._model_output(revision_context, discarded)
            revision_citations = output.get("cited_records", [])
            pending = demand_records_from_review(output, revision_context, discarded)
            if pending:
                reassessment = candidate
                revision_citations = [*revision_citations, candidate["supersedes"]]
                context["demand_revision"] = reassessment
        campaigns = campaign_dates or ()
        evidence, history, demand_estimate = ordinary_demand_inputs(self.day, visible, recent, pending or records,
                                                                    campaigns=campaigns)
        planning_demand = demand_estimate
        last_sale = visible
        if self.sellout_growth_percent and visible["demand_type"] == "unknown":
            last_sale = next((e["observation"] for e in reversed(recent)
                              if e["observation"]["demand_type"] != "unknown"), visible)
        if (self.sellout_growth_percent and last_sale["demand_type"] == "lower_bound"
                and last_sale["closing_stock"] == closing_stock == listing_stock == 0 and not stock_risk):
            # Probe above observed sales without turning a sellout into exact demand evidence.
            sellout_floor = Fraction(last_sale["units_sold"] * (100 + self.sellout_growth_percent), 100)
            if sellout_floor > (demand_estimate.daily_mean or 0):
                planning_demand = replace(demand_estimate, daily_mean=sellout_floor)
                context["sellout_target_units"] = ceil(sellout_floor) + self.safety_stock_units
        if self.adaptive_demand is not None:
            forecast = self.adaptive_demand.review(visible, planning_demand.daily_mean, self.sellout_growth_percent)
            if forecast and not forecast["adopted"]:
                context["pattern_trial"] = forecast
            elif forecast:
                forecast["target"] = forecast["units"] + self.safety_stock_units
                context["forecast"] = forecast
                context.pop("sellout_target_units", None)
                planning_demand = replace(demand_estimate, daily_mean=Fraction(forecast["units"]))
        decision = decide(self.day, history, campaigns, stock, {"lead_time": 1, "supplier_cap": None},
                          at_close=True, demand_estimate=planning_demand, safety_stock_units=self.safety_stock_units)
        if "forecast" in context:
            decision = replace(decision, reason="learned demand pattern plus safety stock")
        elif "sellout_target_units" in context:
            decision = replace(decision, reason="sellout adjustment plus safety stock")
        economics = dict(expected_demand=planning_demand.daily_mean or 0, closing_stock=closing_stock,
                         unit_margin=self.unit_margin, holding_cost=self.holding_cost_per_unit_day,
                         order_fee=self.order_fixed_cost)
        terms = self.restock_terms
        if terms:
            affordable = max(0, int((self.cash - self.order_fixed_cost) // terms.unit_cost))
            space = max(0, terms.capacity_units - closing_stock)
            context["restock_limits"] = {"cash": str(self.cash), "affordable": affordable, "space": space,
                                         "minimum": terms.minimum_order, "unit_cost": str(terms.unit_cost)}

        def feasible_order(proposal, minimum, cap):
            if not terms:
                return supplier_order(proposal, minimum, cap, economics)
            minimum = max(minimum or 0, terms.minimum_order)
            limit = min(affordable, space)
            if cap is not None:
                limit = min(limit, cap)
            order = supplier_order(proposal, minimum, limit, economics)
            if proposal.orderQty and limit < max(proposal.orderQty, minimum):
                bounds = [name for name, n in (("cash", affordable), ("storage space", space), ("supplier cap", cap)) if n == limit]
                reason = "Limited by " + " and ".join(bounds)
                if limit < minimum:
                    reason += " below the minimum order"
                return replace(order, reason=reason)
            return order
        if self.safety_stock_units:
            context["safety_stock_units"] = self.safety_stock_units
        context["policy_proposal"] = asdict(decision)
        context["review_supplier_cap"] = self.review_supplier_cap
        if seller_notice is not None:
            answers.append(seller_event(context, seller_notice))
        disclosure, challenged = known_minimum(context, answers)
        cap = applicable_cap(context, answers)
        minimum = moq_units(disclosure)
        cap_candidate = supplier_order(decision, minimum, None, economics).orderQty
        without_minimum = supplier_order(decision, None, cap, economics).orderQty
        relevance = relevant_rules(context, cap_candidate, without_minimum, minimum, challenged)
        context["question_options"] = [q["kind"] for q in relevance
                                       if q["kind"] != "supplier_cap" or cap is None]
        context["seller_notices"] = list(answers)
        output = self._model_output(context, discarded)
        kind = output.get("question")
        if kind is not None:
            if kind in context["question_options"]:
                question = next(q for q in relevance if q["kind"] == kind)
                questions.append(question)
                answer = self.seller(self.day, self.sku, kind) if self.seller else None
                answers.append(seller_event(context, answer or SellerAnswer("unknown"), question=kind))
            else:
                discarded.append("Seller question could not change the action.")
        citations = [*revision_citations, *output.get("cited_records", [])]
        cited = [r["ref"] for r in records if r["ref"] in citations]
        disclosure, _ = known_minimum(context, answers)
        pending.extend(demand_records_from_review(output, context, discarded))
        attempts, responses = [], []
        cap = applicable_cap(context, answers)
        decision = feasible_order(decision, moq_units(disclosure), cap)
        if questions:
            decision = replace(decision, question=questions[0]["kind"])
        for event in answers:
            reply_output = self._model_output({**context, "phase": "seller_answer",
                                              "seller_answer": event}, discarded)
            for proposal in reply_output.get("records", []):
                verified = validated_seller_record(proposal, event)
                if verified is None:
                    discarded.append("Seller Record proposal lacks a matching dated answer.")
                else:
                    pending.append(verified)
        approvals = {e["units"] for e in answers if e["kind"] == "purchase_approval"
                     and e["valid_from"] == day}
        for attempt_index in range(2):
            quantity = decision.orderQty
            above_permission = self.authorized_units is not None and quantity > self.authorized_units
            if quantity <= 0 or (above_permission and quantity not in approvals):
                break
            reply = self.supplier(self.day, self.sku, quantity)
            response = reply if isinstance(reply, SupplierResponse) else SupplierResponse(reply, self.sku)
            accepted = response.accepted_units
            if type(accepted) is not int or not 0 <= accepted <= quantity:
                raise ValueError("Supplier accepted units must be a whole quantity within the submission.")
            attempts.append(Submission(quantity, response))
            event = {**asdict(response), "id": f"{prefix}/submission-{attempt_index + 1}",
                     "day": day, "run_id": self.run_id, "supplier_id": self.supplier_id,
                     "submitted_sku": self.sku, "submitted_units": quantity}
            responses.append(event)
            output = self._model_output({**context, "phase": "supplier_response",
                                         "supplier_response": event, "supplier_responses": responses,
                                         "minimum_disclosure": disclosure},
                                        discarded)
            minimum = disclosed_minimum(event)
            for proposal in output.get("records", []):
                record = (validated_moq_record(proposal, event)
                          or validated_challenge(proposal, disclosure, event))
                if record is not None:
                    pending.append(record)
                else:
                    discarded.append("Supplier MOQ proposal lacks a matching dated disclosure.")
            if attempt_index or minimum is None or not response.before_cutoff:
                break
            disclosure = event
            decision = feasible_order(decision, minimum, cap)

        submitted = attempts[-1].submitted_units if attempts else None
        accepted = attempts[-1].response.accepted_units if attempts else None
        fee = self.order_fixed_cost if accepted else Decimal(0)
        if terms:
            # Purchases settle at close. Today's sales become spendable the next morning.
            self.cash -= (accepted or 0) * terms.unit_cost + fee
            self.cash += sold * (terms.unit_cost + self.unit_margin)
        written = [self.store.save(run_id=self.run_id, supplier_id=self.supplier_id, sku=self.sku,
                                   day=self.day, record=r) for r in pending] if self.store else []
        review = ClosingReview(self.day, self.sku, delivered, sold, closing_stock, holding_cost,
                               decision, submitted, accepted, fee, tuple(attempts), visible,
                               tuple(records), tuple(cited), tuple(written), tuple(discarded),
                               demand_estimate, tuple(evidence),
                               tuple(questions), tuple(answers), tuple(relevance), reassessment)
        self._episodes = [*recent, {"observation": visible, "decision": asdict(decision),
                                    "supplier_responses": responses, "seller_questions": questions,
                                    "seller_answers": answers, "restock_fee": str(fee)}]
        self._paused = decision.pauseListing
        self._awaiting_stock_count = decision.unknown_sellable_stock
        self.stock = closing_stock
        self._incoming = accepted or 0
        self.day += timedelta(days=1)
        return deepcopy(review)

    def _model_output(self, context: dict, discarded: list[str]) -> dict:
        try:
            output = validate_proposal(self.model(REVIEW_PROMPT, deepcopy(context)))
        except ValueError as exc:
            discarded.append(f"Invalid model JSON: {exc}")
            return {}
        supplied = {record["ref"] for record in context["records"]}
        if any(ref not in supplied for ref in output.get("cited_records", [])):
            discarded.append("The model cited a Record version not supplied for this review.")
            return {}
        return output


if __name__ == "__main__":
    simulator = StockReviewSimulator(
        sku="A", first_day=date(2026, 12, 2), initial_stock=10, authorized_units=2,
        supplier=lambda day, sku, units: units, holding_cost_per_unit_day=Decimal("0.05"),
        order_fixed_cost=Decimal("3.00"))
    for demand in (6, 6):
        print(json.dumps(asdict(simulator.run_day(demand=demand)), default=str))
