"""Dated seller statements and the questions they can resolve at closing review."""

from dataclasses import dataclass
from datetime import date

from backend.review_records import scoped_id


@dataclass(frozen=True)
class SellerAnswer:
    """A statement supplied by the seller or a simulator fixture, independently of model output."""

    kind: str
    units: int | None = None
    effective_from: date | None = None

    def __post_init__(self):
        if self.kind == "unknown":
            if self.units is not None:
                raise ValueError("An unknown answer cannot disclose a quantity.")
        elif self.kind not in ("standing_cap", "cap_exception", "purchase_approval", "standing_moq"):
            raise ValueError("Unsupported kind of seller answer.")
        elif type(self.units) is not int or self.units < 0:
            raise ValueError("A seller answer requires a nonnegative whole quantity.")


def seller_event(context, answer, *, question=None):
    day = context["day"]
    valid_from = answer.effective_from.isoformat() if answer.effective_from else day
    rule = {"purchase_approval": "purchase_approval", "standing_moq": "supplier_moq",
            "unknown": question}.get(answer.kind) or "supplier_cap"
    return {
        "kind": answer.kind, "units": answer.units, "day": day,
        "valid_from": valid_from,
        "valid_until": valid_from if answer.kind in ("purchase_approval", "cap_exception", "unknown") else None,
        "run_id": context["run_id"], "supplier_id": context["supplier_id"],
        "sku": context["sku"], "fact_key": scoped_id("supplier", context["supplier_id"],
                                                       context["sku"], rule),
        "id": scoped_id(context["run_id"], context["supplier_id"], context["sku"], day,
                        "seller-reply" if question else "seller-notice"),
        "question": question,
    }


def relevant_rules(context, cap_candidate, without_minimum, minimum, challenged):
    relevance = []
    if challenged and 0 < without_minimum < minimum:
        relevance.append(("supplier_moq", without_minimum,
                          f"The proposed {without_minimum} units are below the disputed minimum of {minimum}."))
    if context.get("review_supplier_cap") and cap_candidate:
        relevance.append(("supplier_cap", cap_candidate,
                          f"A supplier maximum could limit the proposed {cap_candidate} units."))
    return [{"kind": rule, "day": context["day"], "reason": reason, "candidate_units": units,
             "fact_key": scoped_id("supplier", context["supplier_id"], context["sku"], rule)}
            for rule, units, reason in relevance]


def applicable_cap(context, answers):
    events = [r["evidence"][-1] for r in context["records"] if r["kind"] in ("supplier_cap", "supplier_cap_exception")]
    for episode in context["episodes"]:
        events.extend(episode.get("seller_answers", ()))
    events.extend(answers)
    applicable = [e for e in events if e["kind"] in ("standing_cap", "cap_exception")
                  and e["valid_from"] <= context["day"]
                  and (e["valid_until"] is None or context["day"] <= e["valid_until"])]
    if applicable:
        return max(applicable, key=lambda e: (e["kind"] == "cap_exception", e["valid_from"], e["day"]))["units"]
    return None


def seller_proposal(event):
    if event["kind"] == "standing_moq":
        return {"kind": "supplier_moq", "claim": {"minimum": event["units"]},
                "evidence": [event["id"]], "confidence": "high",
                "decision_impact": "Compare a below-minimum proposal with skipping the order.",
                "falsifier": "A later acceptance or disclosure challenges this minimum."}
    if event["kind"] not in ("standing_cap", "cap_exception"):
        return None
    kind = "supplier_cap" if event["kind"] == "standing_cap" else "supplier_cap_exception"
    return {"kind": kind, "claim": {"maximum": event["units"]},
            "evidence": [event["id"]], "confidence": "high",
            "decision_impact": "Limit a restock to the maximum disclosed by the seller.",
            "falsifier": "A dated seller disclosure replaces this maximum."}


def validated_seller_record(proposal, event):
    supported = seller_proposal(event)
    if not supported or not isinstance(proposal, dict):
        return None
    if any(proposal.get(k) != supported[k] for k in ("kind", "claim", "evidence")):
        return None
    if type(next(iter(proposal["claim"].values()))) is not int:
        return None
    metadata = ("confidence", "decision_impact", "falsifier")
    if not all(isinstance(proposal.get(k), str) and proposal[k].strip() for k in metadata):
        return None
    return {**{k: proposal[k] for k in ("kind", "claim", *metadata)}, "evidence": [event],
            "valid_from": event["valid_from"], "valid_until": event["valid_until"]}


def disclosed_minimum(response: dict) -> int | None:
    minimum = response.get("minimum")
    if (response["accepted_units"] == 0 and response.get("reason") == "below_moq"
            and response.get("sku") == response["submitted_sku"]
            and type(minimum) is int and minimum > response["submitted_units"]):
        return minimum
    return None


def known_minimum(context, answers):
    """Fold dated disclosures and contrary acceptances available to this arm."""
    events = []
    for record in context["records"]:
        if record["kind"] == "supplier_moq":
            events.extend(record["evidence"])
    for episode in context["episodes"]:
        events.extend(episode.get("seller_answers", ()))
        events.extend(episode["supplier_responses"])
    events.extend(answers)
    def effective(event):
        return event.get("valid_from", event["day"]), event["day"], event["id"]

    disclosure, challenged = None, False
    for event in sorted({e["id"]: e for e in events}.values(), key=effective):
        if effective(event)[0] > context["day"]:
            continue
        if "accepted_units" in event:
            if disclosed_minimum(event) is not None:
                disclosure, challenged = event, False
            elif challenge_proposal(disclosure, event):
                challenged = True
        elif event["kind"] == "standing_moq":
            disclosure, challenged = event, False
    return disclosure, challenged


def moq_units(disclosure):
    return disclosure.get("units", disclosure.get("minimum")) if disclosure else None


def challenge_proposal(disclosure, response):
    minimum = moq_units(disclosure)
    if (minimum is None or not 0 < response["accepted_units"] < minimum
            or response.get("sku") not in (None, response["submitted_sku"])):
        return None
    return {"kind": "supplier_moq", "claim": {"minimum": minimum},
            "status": "needs_verification", "evidence": [disclosure["id"], response["id"]],
            "confidence": "low", "decision_impact": "Clarify this minimum when it affects a purchase.",
            "falsifier": "A new dated disclosure resolves the disputed minimum."}


def validated_challenge(proposal, disclosure, response):
    supported = challenge_proposal(disclosure, response)
    if not supported or not isinstance(proposal, dict):
        return None
    if any(proposal.get(k) != supported[k] for k in ("kind", "claim", "status", "evidence", "confidence")):
        return None
    if type(proposal["claim"]["minimum"]) is not int:
        return None
    if not all(isinstance(proposal.get(k), str) and proposal[k].strip() for k in ("decision_impact", "falsifier")):
        return None
    return {**{k: proposal[k] for k in supported}, "evidence": [disclosure, response],
            "valid_from": disclosure.get("valid_from", disclosure["day"]), "valid_until": None}
