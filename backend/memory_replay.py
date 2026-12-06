"""Capture the actual closing review and rerun a frozen close with one version withheld."""

import json
import sqlite3
from contextlib import closing
from copy import copy, deepcopy
from dataclasses import asdict
from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.ordinary_demand import demand_impact
from backend.replay import RecordRef, RecordSnapshot
from backend.review_model import REVIEW_PROMPT, propose_review
from backend.review_records import RecordStore
from backend.stock_review import StockReviewSimulator, SupplierResponse


RATES = dict(unit_margin=Decimal("5"), holding_cost_per_unit_day=Decimal("0.05"),
             order_fixed_cost=Decimal("3"))
FIRST_DAY = date(2026, 12, 1)


def json_data(value):
    """Dates, exact fractional estimates and RM amounts travel as strings in the export."""
    return json.loads(json.dumps(value, default=str))


def capture_day(simulator, **day_inputs):
    calls = []
    model = simulator.model

    def capture(prompt, context):
        call = {"input": deepcopy(context)}
        calls.append(call)
        try:
            output = model(prompt, context)
        except ValueError as exc:
            call["error"] = str(exc)
            raise
        call["output"] = deepcopy(output)
        return output

    simulator.model = capture
    try:
        review = simulator.run_day(**day_inputs)
        refs = {r["ref"]: RecordRef(id=r["ref"].rsplit("@", 1)[0], version=r["version"])
                for r in review.records_supplied}
        snapshots = [RecordSnapshot(**refs[r["ref"]].model_dump(), claim=json.dumps(r["claim"], sort_keys=True))
                     for r in review.records_supplied]
        return json_data({**asdict(review), "model_calls": calls,
                          "available_records": [r.model_dump() for r in snapshots],
                          "cited_records": [refs[ref].model_dump() for ref in review.cited_records]})
    finally:
        simulator.model = model


class ReplayStore(RecordStore):
    """Withhold exactly the selected as-of version, without revealing older versions."""
    omitted = None

    def applicable(self, *args):
        return [r for r in super().applicable(*args) if r["ref"] != self.omitted]


def replay_close(simulator, *, target_ref, fixture_factory, **day_inputs):
    """For each fork, the factory returns a fresh (offline model, supplier, seller) from the same state."""
    if simulator.store is None:
        raise ValueError("Replay requires a context Run with a demand Record.")
    records = simulator.store.applicable(simulator.run_id, simulator.supplier_id, simulator.sku, simulator.day)
    if not any(r["ref"] == target_ref and r["kind"] == "ordinary_demand" for r in records):
        raise ValueError("Select an applicable ordinary demand Record version.")
    # Live collaborators can own connections or mutable reply sequences. Fork only simulator state.
    frozen = copy(simulator)
    frozen.model = frozen.supplier = frozen.seller = None
    result = {"target_ref": target_ref}
    with TemporaryDirectory() as folder, closing(sqlite3.connect(":memory:")) as snapshot:
        with closing(sqlite3.connect(simulator.store.path)) as source:
            source.backup(snapshot)
        for label, omitted in (("with_record", None), ("without_record", target_ref)):
            branch = deepcopy(frozen)
            branch.model, branch.supplier, branch.seller = fixture_factory()
            if simulator.seller is not None and branch.seller is None:
                raise ValueError("Supply the frozen fixture's seller replies for replay.")
            store = ReplayStore(Path(folder) / f"{label}.db")
            with closing(sqlite3.connect(store.path)) as db:
                snapshot.backup(db)
            store.omitted = omitted
            branch.store = store
            result[label] = capture_day(branch, **day_inputs)
    return result


def replay_example(minimum):
    def supplier(day, sku, units):
        if units < minimum:
            return SupplierResponse(0, sku, "below_moq", minimum, before_cutoff=False)
        return units

    # An illustrative author proposes a Record after two dated exact sales. The
    # usual model and Python validator process every other phase and both forks.
    def seed_model(prompt, context):
        output = propose_review(prompt, context)
        if context["phase"] == "review" and context["day"] == "2026-12-02":
            previous = context["episodes"][-1]["observation"]
            current = context["observation"]
            units = [r["units_sold"] for r in (previous, current)]
            output["records"].append({
                "kind": "ordinary_demand", "claim": {"expected_range": [min(units), max(units)]},
                "evidence": [previous["id"], current["id"]], "confidence": "moderate",
                "decision_impact": demand_impact(context["sku"], units),
                "falsifier": "Comparable ordinary days consistently fall outside the expected range."})
        return output

    with TemporaryDirectory() as folder:
        sim = StockReviewSimulator(
            sku="A", arm="context", run_id="frozen-review", record_path=Path(folder) / "source.db",
            first_day=date(2026, 11, 30) if minimum else FIRST_DAY, initial_stock=33 if minimum else 16,
            authorized_units=20, history_days=1, supplier=supplier, model=seed_model, **RATES)
        if minimum:
            sim.run_day(demand=17)  # Late disclosure; the rejected unit never arrives.
        sim.run_day(demand=4)
        written = sim.run_day(demand=5).records_written
        target = next(r["ref"] for r in written if r["kind"] == "ordinary_demand")
        sim.history_days = 0  # Freeze this review with only today's observation in the recent log.
        branches = replay_close(sim, demand=6, target_ref=target,
                                fixture_factory=lambda: (propose_review, supplier, None))
        return {"source": "offline fixture model", "minimum": minimum, "prompt": REVIEW_PROMPT, **branches}
