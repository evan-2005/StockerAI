"""Export the same example responses served by FastAPI for the static site."""

import json
from pathlib import Path
from shutil import copyfile

from fastapi.encoders import jsonable_encoder

from .main import COMPARISON_BUNDLES, example_comparison, example_score
from .policy_trace import policy_trace
from .replay import SAMPLE, read_replay


def main():
    dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"
    output = dist / "reports"
    output.mkdir(exist_ok=True)
    reports = {"example": example_score(), "replay": read_replay(SAMPLE), "policy": policy_trace()}
    for dataset in COMPARISON_BUNDLES:
        name = "comparison" if dataset == "default" else f"comparison-{dataset}"
        reports[name] = example_comparison(dataset)
    for name, report in reports.items():
        (output / f"{name}.json").write_text(
            json.dumps(jsonable_encoder(report), separators=(",", ":")), encoding="utf-8")
    for route in ("comparison", "evaluation", "evaluation/replay", "evaluation/policy"):
        folder = dist / route
        folder.mkdir(parents=True, exist_ok=True)
        copyfile(dist / "index.html", folder / "index.html")


if __name__ == "__main__":
    main()
