"""Read the saved 2 December S3 decision slice without executing an arm."""

import json
import os
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, ValidationError, model_validator


router = APIRouter()
ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "backend" / "fixtures" / "campaign-replay.json"
SCENARIO = ROOT / "scenarios" / "S3-campaign-transfer.json"
Version = Annotated[int, Field(strict=True, gt=0)]


class RecordRef(BaseModel):
    id: str = Field(min_length=1)
    version: Version

    @property
    def key(self):
        return self.id, self.version


class RecordSnapshot(RecordRef):
    claim: str = Field(min_length=1)


class SavedDecision(BaseModel):
    seed: int = Field(strict=True)
    arm: Literal["control", "context", "deterministic", "oracle"]
    orderQty: int = Field(strict=True, ge=0)
    available_records: list[RecordSnapshot]
    cited_records: list[RecordRef]

    @model_validator(mode="after")
    def check_evidence(self):
        supplied = {record.key for record in self.available_records}
        if len(supplied) != len(self.available_records):
            raise ValueError("Duplicate supplied record version.")
        if self.arm == "control" and supplied:
            raise ValueError("Control received durable records.")
        for ref in self.cited_records:
            if ref.key not in supplied:
                raise ValueError(f"{self.arm} cited {ref.id} v{ref.version} outside its supplied records.")
        return self


class ReplayBundle(BaseModel):
    source: Literal["fixture", "saved-run"]
    scenario_id: Literal["S3-campaign-transfer"]
    sku: Literal["C"]
    date: Literal["2026-12-02"]
    decisions: list[SavedDecision]


def read_replay(path: Path):
    bundle = ReplayBundle.model_validate_json(path.read_bytes())
    return build_replay(bundle)


def build_replay(bundle: ReplayBundle):
    scenario = json.loads(SCENARIO.read_bytes())
    seeds = {seed: {"decisions": {}, "errors": []} for seed in scenario["seeds"]}
    for decision in bundle.decisions:
        if decision.seed not in seeds:
            raise ValueError(f"Unexpected S3 seed {decision.seed}.")
        group = seeds[decision.seed]
        if decision.arm in group["decisions"]:
            raise ValueError(f"Duplicate {decision.arm} decision for seed {decision.seed}.")
        snapshots = {record.key: record for record in decision.available_records}
        group["decisions"][decision.arm] = {
            "orderQty": decision.orderQty,
            "available_records": decision.available_records,
            "cited_records": [snapshots[ref.key] for ref in decision.cited_records],
        }
    for seed, group in seeds.items():
        for arm in scenario["arms"]:
            if arm not in group["decisions"]:
                group["errors"].append(f"Missing {arm} decision for S3 seed {seed}, SKU C on {bundle.date}.")
    return {**bundle.model_dump(exclude={"decisions"}), "seeds": seeds}


@router.get("/api/evaluation/replay")
def campaign_replay():
    path = Path(os.environ.get("S3_REPLAY_FILE") or SAMPLE)
    try:
        return read_replay(path)
    except OSError as exc:
        raise HTTPException(422, "Integration error: the saved replay file could not be read.") from exc
    except ValidationError as exc:
        first = exc.errors(include_input=False)[0]
        location = ".".join(str(part) for part in first["loc"])
        raise HTTPException(422, f"Integration error at {location or 'replay'}: {first['msg']}") from exc
    except ValueError as exc:
        raise HTTPException(422, f"Integration error: {exc}") from exc
