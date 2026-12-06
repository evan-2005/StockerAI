"""Seller-visible ordinary-day demand evidence for a closing stock review."""

from datetime import date, timedelta
from fractions import Fraction
from math import ceil
from urllib.parse import unquote

from estimator import SalesDay, estimate


DEMAND_PROMPT = """
During "review" you may propose an ordinary_demand Record when dated visible sales
can inform a future ordinary restock. Cite exact sales observation IDs in "evidence".
Copy the minimum and maximum of the cited fully available days into
"claim":{"expected_range":[low,high]}. Sellouts give a lower bound; all-day
unavailability gives unknown demand. Only a fully available day supplies exact sales.
If no visible day has exact sales, return "records": [] during "review", even after a sellout.
Identify a decision the evidence could change after recent exact days expire:
"decision_impact":{"decision":"ordinary_restock","sku":"<current SKU>",
"closing_stock":0,"proposed_units":<mean exact units rounded up>}.
Here proposed_units is the initial policy proposal before supplier limits.
Include nonempty "confidence" and "falsifier". Cite applicable ordinary_demand
Record refs in "cited_records". Only propose an initial claim when none applies.
During "demand_revision", when today's exact sales are outside an existing range or a sellout exceeds its
upper limit, propose {"kind":"ordinary_demand_revision","action":"flag",
"supersedes":"<applicable Record ref>","evidence":["<today's sales id>"]}.
An unknown day or a sellout at or below the upper limit is inconclusive.
Look for a distinct earlier observation on the same side in pending_contradictions
or in Episodes after last_assessed_on (written_on for the initial claim). If found,
use action "reassess" and cite the earliest matching ID followed by today's.
Use only these four fields. Python recalculates the estimate from dated sales."""


def ordinary_demand_inputs(day: date, observation: dict, episodes: list, records: list, *, campaigns=()):
    """Use the 14-day estimator window plus distinct dates retained by applicable Records."""
    retained = {row["day"]: row for record in records if record["kind"] == "ordinary_demand"
                for row in record["evidence"]}
    first_day = (day - timedelta(days=13)).isoformat()
    rows = retained.copy()
    for episode in episodes:
        row = episode["observation"]
        if row["day"] >= first_day:
            rows[row["day"]] = row
    rows[observation["day"]] = observation
    # Superseded observations remain historical facts but stop representing the current pattern.
    since = max((r.get("estimate_since", "") for r in records if r["kind"] == "ordinary_demand"),
                default="")
    evidence = [rows[d] for d in sorted(rows) if d >= since]
    history = [SalesDay(date.fromisoformat(row["day"]), row["units_sold"], row["available_all_day"])
               for row in evidence]
    result = estimate(history, day + timedelta(days=1), campaigns,
                      retained_dates={date.fromisoformat(d) for d in retained})
    return evidence, history, result


def demand_impact(sku: str, exact_sales: list[int]) -> dict:
    # At zero closing stock with no remaining exact days, the unaided policy proposes zero.
    return {"decision": "ordinary_restock", "sku": sku, "closing_stock": 0,
            "proposed_units": ceil(Fraction(sum(exact_sales), len(exact_sales)))}


def propose_demand(context: dict) -> dict | None:
    if any(r["kind"] == "ordinary_demand" for r in context["records"]):
        return None
    observations = [ep["observation"] for ep in context["episodes"]] + [context["observation"]]
    observations = [row for row in observations if row["day"] not in context.get("campaign_dates", ())]
    exact = [row["units_sold"] for row in observations if row["available_all_day"]]
    if len(exact) < 3 or not any(exact):
        return None
    return {"kind": "ordinary_demand", "claim": {"expected_range": [min(exact), max(exact)]},
            "evidence": [row["id"] for row in observations], "confidence": "moderate",
            "decision_impact": demand_impact(context["sku"], exact),
            "falsifier": "Comparable ordinary days consistently fall outside the expected range."}


def contradiction(observation: dict, bounds: list[int]) -> str | None:
    units = observation["units_sold"]
    if observation["demand_type"] != "unknown" and units > bounds[1]:
        return "above"
    if observation["demand_type"] == "exact" and units < bounds[0]:
        return "below"
    return None


def propose_revision(record: dict, context: dict) -> dict | None:
    today = context["observation"]
    campaigns = context.get("campaign_dates", ())
    if today["day"] in campaigns:
        return None
    bounds = record["claim"]["expected_range"]
    direction = contradiction(today, bounds)
    if today["day"] <= record["written_on"] or direction is None:
        return None
    since = record.get("last_assessed_on", record["written_on"])
    candidates = [row for row in record["evidence"] if row["id"] in record.get("pending_contradictions", [])]
    candidates.extend(ep["observation"] for ep in context["episodes"] if ep["observation"]["day"] > since)
    prior = min((row for row in candidates if row["day"] not in campaigns and row["day"] < today["day"]
                 and contradiction(row, bounds) == direction),
                key=lambda row: row["day"], default=None)
    return {"kind": "ordinary_demand_revision", "supersedes": record["ref"],
            "action": "reassess" if prior else "flag",
            "evidence": [prior["id"], today["id"]] if prior else [today["id"]]}


def validate_revision(proposal: dict, context: dict) -> dict:
    record = next((r for r in context["records"] if r["kind"] == "ordinary_demand"), None)
    if record is None or proposal.get("supersedes") != record["ref"]:
        raise ValueError("Ordinary demand revision must cite the applicable Record version.")
    triggers = resolve_evidence(proposal, context)
    today = context["observation"]
    if proposal != propose_revision(record, context):
        raise ValueError("Ordinary demand revision lacks a matching action and dated contradictions.")
    revised = {**record, "supersedes": record["ref"], "valid_from": today["day"],
               "evidence": [*record["evidence"], today]}
    if proposal["action"] == "flag":
        return {**revised, "status": "flagged",
                "last_assessed_on": record.get("last_assessed_on", record["written_on"]),
                "pending_contradictions": [*record.get("pending_contradictions", []), today["id"]]}

    rows = {row["day"]: row for row in record["evidence"]} | triggers
    revised.update(last_assessed_on=today["day"], evidence=[rows[d] for d in sorted(rows)])
    if all(row["demand_type"] == "lower_bound" for row in triggers.values()):
        # The estimate still lacks a new exact observation. Stay flagged for the next one.
        pending = [ref for ref in record.get("pending_contradictions", []) if ref not in proposal["evidence"]]
        return {**revised, "status": "flagged", "pending_contradictions": [*pending, today["id"]]}

    since = min(triggers)
    for episode in context["episodes"]:
        row = episode["observation"]
        if row["day"] >= since:
            rows[row["day"]] = row
    revised["evidence"] = [rows[d] for d in sorted(rows)]
    exact = [row["units_sold"] for d, row in rows.items() if d >= since and row["demand_type"] == "exact"]
    revised.update(status="active", pending_contradictions=[], estimate_since=since,
                   claim={"expected_range": [min(exact), max(exact)]},
                   decision_impact=demand_impact(context["sku"], exact))
    return revised


def resolve_evidence(proposal: dict, context: dict) -> dict:
    sources = {row["id"]: row for r in context["records"] if r["kind"] == "ordinary_demand"
               for row in r["evidence"]}
    for row in [ep["observation"] for ep in context["episodes"]] + [context["observation"]]:
        sources[row["id"]] = row
    refs = proposal.get("evidence")
    if not isinstance(refs, list) or not refs or not all(isinstance(ref, str) for ref in refs):
        raise ValueError("Ordinary demand requires dated sales citations.")
    evidence = {}
    for ref in refs:
        if ref not in sources:
            parts = [unquote(part) for part in ref.split("/")]
            if len(parts) == 5:
                if parts[0] != context["run_id"]:
                    raise ValueError("Ordinary demand citation belongs to another Run.")
                if parts[2] != context["sku"]:
                    raise ValueError("Ordinary demand citation belongs to another SKU.")
                if parts[3] > context["day"]:
                    raise ValueError("Ordinary demand citation is future-dated.")
            raise ValueError("Ordinary demand citation was not visible in this review.")
        row = sources[ref]
        evidence[row["day"]] = row
    return evidence


def validate_demand(proposal: dict, context: dict) -> dict:
    """Resolve opaque citations against what the model saw, then reconstruct supported facts."""
    for field, label in (("sku", "SKU"), ("run_id", "Run"), ("supplier_id", "supplier")):
        if field in proposal and proposal[field] != context[field]:
            raise ValueError(f"Ordinary demand proposal belongs to another {label}.")
    evidence = resolve_evidence(proposal, context)
    if any(day in context.get("campaign_dates", ()) for day in evidence):
        raise ValueError("An ordinary demand Record requires ordinary-day observations.")
    exact = [row["units_sold"] for row in evidence.values() if row["available_all_day"]]
    bounds = proposal.get("claim")
    if (not exact or bounds != {"expected_range": [min(exact), max(exact)]}
            or any(type(n) is not int for n in bounds["expected_range"])):
        raise ValueError("Ordinary demand range lacks matching exact observations.")
    impact = demand_impact(context["sku"], exact)
    proposed = proposal.get("decision_impact")
    if (not impact["proposed_units"] or proposed != impact or type(proposed["proposed_units"]) is not int
            or type(proposed["closing_stock"]) is not int):
        raise ValueError("Ordinary demand proposal lacks a supported future restock decision impact.")
    if not all(isinstance(proposal.get(k), str) and proposal[k].strip() for k in ("confidence", "falsifier")):
        raise ValueError("Ordinary demand proposal needs confidence and a falsifier.")
    if any(r["kind"] == "ordinary_demand" for r in context["records"]):
        raise ValueError("An applicable ordinary demand inference already exists.")
    return {"kind": "ordinary_demand", "claim": bounds, "evidence": [evidence[d] for d in sorted(evidence)],
            "confidence": proposal["confidence"], "falsifier": proposal["falsifier"], "decision_impact": impact,
            "status": "active", "valid_from": context["day"], "valid_until": None}


def demand_records_from_review(output: dict, context: dict, discarded: list[str]) -> list[dict]:
    pending = []
    revising = context["phase"] == "demand_revision"
    expected_kind = "ordinary_demand_revision" if revising else "ordinary_demand"
    for proposal in output.get("records", []):
        kind = proposal.get("kind") if isinstance(proposal, dict) else None
        if kind != expected_kind:
            discarded.append(f"Unexpected Record kind for the {context['phase']} phase.")
            continue
        try:
            if pending:
                raise ValueError("An ordinary demand Record is already pending at this close.")
            pending.append(validate_revision(proposal, context) if revising else validate_demand(proposal, context))
        except ValueError as exc:
            discarded.append(str(exc))
    return pending
