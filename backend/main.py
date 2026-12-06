from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .supplier_week import COMPARISON_DAYS, recorded_week
from .restock_terms import RestockTerms
from .policy_trace import policy_trace
from .scoring import EXAMPLE, SavedRun, score_run
from .replay import router as replay_router
from .comparison import ROOT, SAMPLE as COMPARISON_SAMPLE, compare, read_suite

ComparisonDataset = Literal["default", "registered", "next-day", "buyer-orders-offline", "buyer-orders-live"]
COMPARISON_BUNDLES = {
    "default": COMPARISON_SAMPLE,
    "registered": ROOT / "runs" / "registered-baselines.json.gz",
    "next-day": ROOT / "runs" / "next-day-baselines.json.gz",
    "buyer-orders-offline": ROOT / "runs" / "campaign-suite-offline-buyer-orders.json.gz",
    "buyer-orders-live": ROOT / "runs" / "S3-seeds-1-5-gpt-5-mini-buyer-orders.json.gz",
}

app = FastAPI()
app.include_router(replay_router)
app.add_api_route("/api/evaluation/policy", policy_trace, methods=["GET"])


@app.get("/api/evaluation/comparison")
def example_comparison(dataset: ComparisonDataset = "default"):
    return compare(read_suite(COMPARISON_BUNDLES[dataset]))


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/evaluation/example")
def example_score():
    return score_run(SavedRun.model_validate_json(EXAMPLE.read_bytes()))


@app.post("/api/evaluation/score")
def score(run: SavedRun):
    try:
        return score_run(run)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class DemandPattern(BaseModel):
    terms: RestockTerms = RestockTerms()
    buyers: Annotated[list[Annotated[int, Field(strict=True, ge=0, le=2**31 - 1)]],
                      Field(min_length=COMPARISON_DAYS, max_length=COMPARISON_DAYS)]


@app.post("/api/simulation/week")
def simulate_demand_pattern(pattern: DemandPattern):
    return recorded_week(pattern.buyers, pattern.terms)
