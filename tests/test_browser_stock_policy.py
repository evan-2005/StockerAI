import json
import subprocess
import unittest
from datetime import date, timedelta
from pathlib import Path

from estimator import SalesDay
from policy import StockState, decide


ROOT = Path(__file__).resolve().parents[1]
BROWSER_REPLAY = """
import {readFileSync} from 'node:fs';
import {makeWorld, policies, simulate} from './frontend/src/simulation.js';
import {normalize} from './frontend/src/settings.js';

const fixture = JSON.parse(readFileSync(0, 'utf8'));
const settings = normalize({dailyLimit: 27, maxUnits: 20,
  minimums: {[fixture.id]: {A: 12, B: 9, C: 5}}});
const days = await simulate(fixture, makeWorld(fixture, 4), policies.usual, undefined, settings);
console.log(JSON.stringify(days));
"""


class BrowserStockPolicyTests(unittest.TestCase):
    def test_decisions_match_python_when_seller_limits_change_receipts(self):
        for path in sorted((ROOT / "scenarios").glob("S*.json")):
            config = json.loads(path.read_bytes())
            replay = subprocess.run(
                ["node", "--input-type=module", "-e", BROWSER_REPLAY], cwd=ROOT,
                input=json.dumps(config), text=True, stdout=subprocess.PIPE, check=True,
            )
            days = json.loads(replay.stdout)
            self.assertTrue(any(row["order"] != row["proposed"] for day in days for row in day["rows"]))
            campaigns = set(map(date.fromisoformat, config["shop"]["campaigns"]))
            for index, sku in enumerate(config["skus"]):
                history, inbound, replies = [], [], {}
                for day in days:
                    today = date.fromisoformat(day["date"])
                    row = day["rows"][index]
                    where = f"{config['id']} / {today} / {sku['id']}"
                    self.assertEqual(row["arrived"], sum(q for due, q in inbound if due == today), where)
                    inbound = [(due, q) for due, q in inbound if due > today]
                    stock = StockState(row["available"], listing_paused=row["paused"],
                                       confirmed_inbound=tuple(inbound))
                    expected = decide(today, history, campaigns, stock, replies)
                    self.assertEqual((row["proposed"], row["question"], row["policyReason"]),
                                     (expected.orderQty, expected.question, expected.reason), where)
                    if expected.question == "lead_time":
                        replies["lead_time"] = sku["lead_time_days"]
                    if expected.question == "supplier_cap":
                        replies["supplier_cap"] = config["seller"]["supplier_cap"][sku["id"]]
                    if row["order"]:
                        inbound.append((today + timedelta(days=sku["lead_time_days"]), row["order"]))
                    history.append(SalesDay(today, row["sold"],
                                            not row["paused"] and row["available"] > row["sold"]))
