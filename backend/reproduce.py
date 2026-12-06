"""Recalculate a saved comparison and serve its scoreboard and replay together."""

import argparse
import json
import shutil
import socket
import subprocess
import webbrowser
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .comparison import ROOT, SAMPLE, compare, read_suite
from .main import ComparisonDataset, app as evaluation_api, example_comparison


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, default=SAMPLE)
    parser.add_argument("--json", action="store_true", help="Print scores and replay without starting a server")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=0, help="Local port (default: choose a free port)")
    args = parser.parse_args()
    result = jsonable_encoder(compare(read_suite(args.bundle)))
    if args.json:
        print(json.dumps(result, sort_keys=True))
        return

    frontend = ROOT / "frontend"
    npm = shutil.which("npm.cmd") or shutil.which("npm")
    if not npm:
        parser.error("Install Node.js and npm to build the comparison screen.")
    subprocess.run([npm, "run", "build"], cwd=frontend, check=True)
    dist = frontend / "dist"
    app = FastAPI()

    @app.get("/api/evaluation/comparison")
    def comparison(dataset: ComparisonDataset = "default"):
        return result if dataset == "default" else example_comparison(dataset)

    @app.get("/api/evaluation/replay")
    def replay():
        return result["replay"]

    app.include_router(evaluation_api.router)

    @app.get("/evaluation")
    @app.get("/evaluation/policy")
    @app.get("/evaluation/replay")
    @app.get("/comparison")
    def page():
        return FileResponse(dist / "index.html")

    app.mount("/", StaticFiles(directory=dist, html=True))

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", args.port))
        listener.listen()
        url = f"http://127.0.0.1:{listener.getsockname()[1]}/comparison"
        print(f"Comparison ({result['source']}): {url}", flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        uvicorn.Server(uvicorn.Config(app)).run(sockets=[listener])


if __name__ == "__main__":
    main()
