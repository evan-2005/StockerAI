"""Run registered S3 seeds on the ILMU API with capped, resumable requests."""

import argparse
import getpass
import gzip
import hashlib
import json
import os
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from threading import Event

from openai import OpenAI, RateLimitError

from .comparison import CAMPAIGN, REVISION, ROOT, Suite, compare
from .ilmu_review import DEFAULT_BASE_URL, IlmuReviewModel, parse_proposal
from .next_day_baselines import simulate_seed
from .review_model import propose_review

MODEL = os.getenv("ILMU_MODEL", "ilmu-glm-5.3-flash")
CAP = 10_000_000_000  # nano-USD
MAX_OUTPUT = 2048
# Reserve the entire context window at uncached input price, plus bounded output.
RESERVATION = 400_000 * 250 + MAX_OUTPUT * 2000


def ledger_path(seed):
    group = "seed-1" if seed == 1 else "seeds-2-5"
    return ROOT / f"runs/local/S3-{group}-ilmu.sqlite3"


def bundle_path(seed):
    return ROOT / f"runs/S3-seed-{seed}-ilmu-buyer-orders.json.gz"


def reserve(db, digest, context, seed=1):
    with db:
        db.execute("BEGIN IMMEDIATE")
        used = db.execute("SELECT coalesce(sum(cost),0) FROM calls").fetchone()[0]
        if used + RESERVATION > CAP:
            raise RuntimeError("Insufficient room under the US$10 cap for another request.")
        call_id = db.execute("INSERT INTO calls(hash,day,sku,phase,cost) VALUES(?,?,?,?,?)",
                             (digest, context["day"], context["sku"], context["phase"], RESERVATION)).lastrowid
        if seed != 1:
            db.execute("UPDATE calls SET seed=? WHERE id=?", (seed, call_id))
        return call_id


def invoke(db, model, prompt, context, seed=1):
    message = json.dumps([MODEL, MAX_OUTPUT, prompt, context], sort_keys=True, allow_nan=False)
    digest = hashlib.sha256(message.encode()).hexdigest()
    row = db.execute("SELECT proposal FROM calls WHERE hash=? AND proposal IS NOT NULL", (digest,)).fetchone()
    if row:
        return json.loads(row[0])
    if model is None:
        raise RuntimeError("Combined replay encountered an input without a matching live response.")
    for attempt in range(8):
        call_id = reserve(db, digest, context, seed)
        try:
            response = model.request(prompt, context, max_output_tokens=MAX_OUTPUT)
            break
        except RateLimitError as exc:
            if exc.code != "rate_limit_exceeded":
                raise
            # This rejection occurred before generation. Timeout reservations stay in place.
            with db:
                db.execute("UPDATE calls SET cost=0 WHERE id=?", (call_id,))
            if attempt == 7:
                raise
            headers = exc.response.headers
            delay = float(headers.get("retry-after-ms", "0")) / 1000
            retry_after = headers.get("retry-after", "0")
            if retry_after.replace(".", "", 1).isdigit():
                delay = max(delay, float(retry_after))
            time.sleep(max(delay, min(60, 2 ** (attempt + 1))))
    usage = response.usage
    if usage is None:
        raise RuntimeError("The API returned no metering. The reservation is retained.")
    cached = 0
    cost = (usage.prompt_tokens - cached) * 250 + cached * 25 + usage.completion_tokens * 2000
    with db:
        db.execute("UPDATE calls SET response_id=?,input=?,cached=?,output=?,cost=? WHERE id=?",
                   (response.id, usage.prompt_tokens, cached, usage.completion_tokens, cost, call_id))
    try:
        proposal = parse_proposal(response)
    except ValueError as exc:
        raise RuntimeError(f"Invalid live response {response.id}; usage recorded.") from exc
    with db:
        db.execute("UPDATE calls SET proposal=? WHERE id=?", (json.dumps(proposal), call_id))
    return proposal


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, nargs="+", choices=range(1, 6), default=[1],
                        help="Seeds 2–5 share a single US$10 response ledger")
    parser.add_argument("--replay-only", action="store_true", help="Use the existing response ledger without API calls")
    args = parser.parse_args()
    seeds = [seed for seed in dict.fromkeys(args.seeds) if not bundle_path(seed).exists()]
    if not seeds:
        print("All requested captures already exist.")
        return
    if args.replay_only:
        for seed in seeds:
            save_replay(seed)
        return
    for ledger in {ledger_path(seed) for seed in seeds}:
        ledger.parent.mkdir(exist_ok=True)
        with closing(sqlite3.connect(ledger)) as db:
            db.execute("CREATE TABLE IF NOT EXISTS calls(id INTEGER PRIMARY KEY, hash TEXT, day TEXT, sku TEXT,"
                       "phase TEXT, cost INTEGER, response_id TEXT, input INTEGER, cached INTEGER, output INTEGER,"
                       "proposal TEXT, seed INTEGER DEFAULT 1)")
            db.execute("CREATE INDEX IF NOT EXISTS request_hash ON calls(hash)")
            db.commit()
    stop = Event()
    key = os.getenv("ILMU_API_KEY") or getpass.getpass("ILMU API key: ")
    with OpenAI(api_key=key, base_url=os.getenv("ILMU_API_BASE_URL", DEFAULT_BASE_URL),
                max_retries=0, timeout=90) as client:
        model = IlmuReviewModel(MODEL, client=client)

        def stream(seed, arm, sku):
            # Each SKU has separate episodes and Records. Only exact live-input matches
            # can be reused in the final joint simulation, including all supplier replies.
            run_id = hashlib.sha256(f"{CAMPAIGN}/{seed}/{arm}/next-day".encode()).hexdigest()
            try:
                with closing(sqlite3.connect(ledger_path(seed), timeout=30)) as db:
                    def select(prompt, context):
                        if stop.is_set():
                            raise RuntimeError("Another stream stopped.")
                        if (context["run_id"], context["sku"]) == (run_id, sku):
                            return invoke(db, model, prompt, context, seed)
                        return propose_review(prompt, context)
                    simulate_seed(CAMPAIGN, seed, review_model=select, model_name=MODEL)
                print(f"Completed live reviews for seed {seed}, {arm}/{sku}", flush=True)
            except Exception:
                stop.set()
                raise

        with ThreadPoolExecutor(max_workers=6) as pool:
            jobs = {pool.submit(stream, seed, arm, sku): seed for seed in seeds
                    for arm in ("control", "context") for sku in "ABC"}
            remaining = dict.fromkeys(seeds, 6)
            errors = []
            for job in as_completed(jobs):
                try:
                    job.result()
                    seed = jobs[job]
                    remaining[seed] -= 1
                    if not remaining[seed]:
                        save_replay(seed)
                except Exception as exc:
                    stop.set()
                    errors.append(exc)
            if errors:
                error = next((e for e in errors if str(e) != "Another stream stopped."), errors[0])
                # Authentication errors can contain a portion of the supplied key.
                raise SystemExit(f"Live run stopped: {type(error).__name__} "
                                 f"(HTTP {getattr(error, 'status_code', None)}, "
                                 f"code {getattr(error, 'code', None)}). "
                                 + (str(error) if isinstance(error, RuntimeError) else "Consult the local ledger."))


def save_replay(seed):
    output = bundle_path(seed)
    if output.exists():
        raise SystemExit(f"Existing capture: {output}")
    with closing(sqlite3.connect(ledger_path(seed).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        runs = simulate_seed(CAMPAIGN, seed, review_model=lambda p, c: invoke(db, None, p, c, seed),
                             model_name=f"ILMU Chat Completions {MODEL}")
    suite = Suite(source="saved-run", scenario_revision=REVISION, delivery_timing="next-day", runs=runs)
    result = compare(suite)
    rows = next(s for s in result["scenarios"] if s["id"] == CAMPAIGN)["seeds"]
    row = next(row for row in rows if row["seed"] == seed)
    if len(runs) != 4 or any(score["issues"] or score["status"] == "Incomplete" for score in row["arms"].values()):
        raise RuntimeError("Incomplete order or decision capture")
    with output.open("xb") as stream:
        stream.write(gzip.compress(suite.model_dump_json().encode(), mtime=0))
    print(f"Saved verified comparison to runs/{output.name}", flush=True)


if __name__ == "__main__":
    main()
