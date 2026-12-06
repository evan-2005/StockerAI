"""Shared model contract for a closing review. All inputs and outputs are JSON data."""

from collections.abc import Callable

from backend.ordinary_demand import DEMAND_PROMPT, propose_demand, propose_revision
from backend.seller_review import challenge_proposal, disclosed_minimum, seller_proposal


ReviewModel = Callable[[str, dict], dict]

REVIEW_PROMPT = """Review a seller's visible stock evidence. Return one JSON object:
{"records": [], "cited_records": [], "question": null}.
During "review", populate "cited_records" only with applicable ref values copied from
the input records[].ref. If the input has no Records, return "cited_records": [].
A sales observation ID belongs in the "evidence" of a supported proposal only.
During "supplier_response", a new MOQ requires a response explicitly rejecting this SKU for
reason below_moq with a minimum above the submission.
Use {"kind":"supplier_moq","claim":{"minimum":12},"evidence":["<current response id>"],
"confidence":"high","decision_impact":"<effect on future restocks>","falsifier":"<contrary evidence>"}.
Use the actual disclosed minimum. Acceptance or a bare rejection cannot establish an MOQ.
For review, return question as a single kind from question_options if given, otherwise null.
During seller_answer, a standing_cap answer supports a supplier_cap Record with claim
{"maximum":<answered units>} and evidence [<current seller_answer id>]. Include confidence,
decision_impact and falsifier as above. For cap_exception use supplier_cap_exception with the
same claim. For standing_moq use supplier_moq with the explicit minimum. An unknown answer
supports no Record. If accepted_units is positive and below minimum_disclosure's known minimum for
this SKU, propose supplier_moq with its previous minimum, status "needs_verification", low
confidence and evidence [<minimum_disclosure id>, <current response id>] in that order.
Retain the previous minimum pending clarification. A purchase_approval authorizes only that exact
purchase. Python applies scope, dates, policy and permissions.""" + DEMAND_PROMPT


def validate_proposal(output, *, require_fields=False):
    """Local models may omit empty fields. A completed Responses proposal must include all three."""
    if not isinstance(output, dict):
        raise ValueError("The proposal must be a JSON object.")
    if require_fields and not {"records", "cited_records", "question"} <= output.keys():
        raise ValueError("The proposal requires records, cited_records and question fields.")
    if not isinstance(output.get("records", []), list):
        raise ValueError("Record proposals must be a list.")
    refs = output.get("cited_records", [])
    if not isinstance(refs, list) or not all(isinstance(ref, str) for ref in refs):
        raise ValueError("Cited Record versions must be a list of strings.")
    if not isinstance(output.get("question"), (str, type(None))):
        raise ValueError("A proposed question must be a single kind or null.")
    return output


def propose_review(prompt: str, context: dict) -> dict:
    """Offline reference model for reproducible reviews; accepts the same visible input as an AI."""
    output = {"records": [], "cited_records": [], "question": None}
    if context["phase"] == "review":
        output["cited_records"] = [r["ref"] for r in context["records"]
                                   if r["kind"] in ("supplier_moq", "supplier_cap", "supplier_cap_exception", "ordinary_demand")]
        demand = propose_demand(context)
        if demand:
            output["records"].append(demand)
        options = context.get("question_options", [])
        output["question"] = options[0] if options else None
    elif context["phase"] == "demand_revision":
        record = next(r for r in context["records"] if r["kind"] == "ordinary_demand")
        proposal = propose_revision(record, context)
        if proposal:
            output["records"] = [proposal]
            output["cited_records"] = [record["ref"]]
    elif context["phase"] == "seller_answer":
        proposal = seller_proposal(context["seller_answer"])
        if proposal:
            output["records"].append(proposal)
    else:
        response = context["supplier_response"]
        prior = context.get("minimum_disclosure")
        challenge = challenge_proposal(prior, response)
        if challenge:
            output["records"].append(challenge)
        elif disclosed_minimum(response) is not None:
            output["records"].append({
                "kind": "supplier_moq", "claim": {"minimum": response["minimum"]},
                "evidence": [response["id"]], "confidence": "high",
                "decision_impact": "Compare the minimum purchase with skipping a below-minimum restock.",
                "falsifier": "The supplier accepts a smaller order or discloses a different minimum.",
            })
    return output


def validated_moq_record(proposal: dict, event: dict) -> dict | None:
    minimum = disclosed_minimum(event)
    if (minimum is None or not isinstance(proposal, dict) or proposal.get("kind") != "supplier_moq"
            or proposal.get("claim") != {"minimum": minimum} or type(proposal["claim"]["minimum"]) is not int
            or proposal.get("evidence") != [event["id"]]):
        return None
    metadata = ("confidence", "decision_impact", "falsifier")
    if not all(isinstance(proposal.get(k), str) and proposal[k].strip() for k in metadata):
        return None
    return {**{key: proposal[key] for key in ("kind", "claim", *metadata)}, "evidence": [event],
            "valid_from": event["day"], "valid_until": None}
