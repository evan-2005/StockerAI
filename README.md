# ILMU AI Hackathon

[Open the Stocker inventory simulator](https://stockerai-demo.lovableopossum5.chatgpt.site) or read the [seller scenarios and policy integration guide](scenarios/SELLER-SIMULATOR.md).

## Next-day delivery demo

To inspect the four-arm campaign comparison with the offline review model, run this from the repository root:

```sh
python -m backend.reproduce --bundle runs/campaign-suite-offline-buyer-orders.json.gz --json
```

The saved suite covers S1, S3 and S5 across all five seeds. Each group shares one buyer schedule. The simulator applies stock movements, forced pauses, order limits and costs for all four arms. The control and context policies receive daily closing observations, the public campaign calendar, one-day delivery timing and the last 14 reviews for that SKU. A seller can disclose a cap when asked. Only context retains versioned Records. The exported decisions distinguish proposed quantities, accepted quantities, supplied Records and explicit citations. The simulator exports daily customer orders and seller cancellations. Exact downtime in minutes remains unknown.

To see the paid campaign results, select **ILMU GLM 5.3 Flash · S3 seeds 1–5 · Next-day delivery** in the four-arm comparison, or run `python -m backend.reproduce --bundle runs/S3-seeds-1-5-gpt-5-mini-buyer-orders.json.gz`. Across five matched seeds, context cost RM141,042.70 and control cost RM166,627.95. Context won four seeds and tied seed 4. All four arms qualified on every seed. The replay uses saved responses and requires no API key. Ordinary buyers each request one unit and checkout closes at sellout. The eight-day Test 6 fixture exercises a seller cancellation and the 10% boundary. Earlier unit-only captures retain unknown order counts.

To regenerate S3 seed 1 offline:

```sh
python -m backend.collect_runs --campaign-model offline --scenario S3-campaign-transfer --seed 1 --output my-s3.json.gz
```

Omit both selection flags to regenerate the entire offline suite. To choose a paid run, replace `offline` with an ILMU model ID (e.g. `ilmu-glm-5.3-flash`) and configure `ILMU_API_KEY` in the backend shell. One seed involves 1,122 closing reviews across the two model arms, plus calls for supplier responses, seller answers and demand revisions. Reading a saved bundle uses no credits.

From the repository root with the backend environment active, open the measured scoreboard:

```sh
python -m backend.reproduce --bundle runs/next-day-baselines.json.gz
```

This bundle contains 30 baseline runs across S1, S3 and S5. Every SKU has a known one-day lead time. The deterministic policy asks for the SKU's supplier cap and receives the answer at the next review. Both arms share the same seeded demand and default simulator order limits. The scenarios end on 4 December. In S3 seed 1, both arms ordered zero units of SKU C on 2 December. The deterministic cost was RM31,950.35, including RM30,136 in lost margin. The oracle cost was RM1,914.25. Customer-order counts and exact downtime minutes are pending.

The archived baseline bundle used simulator commit `5dc8dbc3e1eb7147c0b9e5ba5373b43bb3e3941b`. To generate fresh baselines with buyer orders, run `python -m backend.next_day_baselines --output next-day-new.json.gz`. This runs the same simulator as Inventory, checks each opening receipt against the previous day's accepted order and verifies costs against the simulator.

For a custom four-arm runner, add `--delivery-timing next-day` to `backend.collect_runs --runner` below. The runner receives a scenario with the one-day lead time, must disclose that timing to both model arms, and must return `delivery_timing: "next-day"` on each run. The comparison checks this field before pairing runs. Older bundles default to registered timing.

## Reproduce the four-arm comparison

Activate the Python environment and install the backend and locked frontend dependencies once using the setup below. From the repository root, run:

```sh
python -m backend.reproduce
```

This recalculates the saved scores, builds the React screen, and opens the scoreboard and S3 decision replay together on a free local port. No API key is needed. Use `--json` for the same report without the browser or frontend build, or `--no-browser --port 8014` for a fixed local URL. On Windows activate the virtual environment with `.venv\Scripts\Activate.ps1`.

In **Evaluations → Four-arm comparison**, the **Saved dataset** selector switches between the default report, measured registered-delivery baselines, and measured next-day baselines. Runs without control or context results show incomplete coverage.

The included [saved fixture](backend/fixtures/comparison.json.gz) contains **60 synthetic run traces** for the three registered scenarios, four arms and five seeds. The scenario definitions are from commit `3a0b2796ea2cb429a67275cdb2f2dfc747c511f3`. The fixture tests the evaluation software. Its costs and orders are examples, not measured policy performance.

The S3 fixture gives RM500 control, RM440 context and RM400 oracle across four eligible seeds: 60% gap closed. The remaining seed breaches the limit. S1 exercises a zero denominator. S5 exercises a negative result and a missing date. Select a scenario and seed to inspect costs and eligibility. Reset returns to S3, seed 1 and the 2 December decision. All views use the same in-memory report.

### Saved runs and fresh runs

To inspect the **30 original baseline runs with 5/7/10-day delivery** across S1, S3 and S5, use the saved suite:

```sh
python -m backend.reproduce --bundle runs/registered-baselines.json.gz
```

Each of the five seeds per scenario includes deterministic and oracle decisions on the same generated world. The suite uses simulator revision `eed8877123e454c87418684a1197a5d49c072d52` and its default order settings. Each day the deterministic arm uses opening stock and prior completed sales. A scripted seller reply becomes available at the next daily review for that SKU. Each run carries the SHA-256 hash of its world for matching future arms. Fulfilment counts and exact downtime minutes are unavailable throughout the suite.

To open the original **S3, seed 1 baseline demo with 5/7/10-day delivery**, run:

```sh
python -m backend.reproduce --bundle runs/S3-seed-1-comparison.json.gz
```

The deterministic arm costs **RM8,972.70** and the oracle costs **RM2,147.05**. Their 2 December orders for SKU C are **2** and **0** units respectively. Reset reopens this seed. Control and context are pending. The simulator records daily stockout flags but does not capture exact downtime minutes or distinct customer-order counts, so those metrics and the eligibility comparison are unavailable.

The [decision traces](runs/S3-seed-1-baselines-9c31b7c1.json) record the simulator revision and world hash. The [scoring bundle](runs/S3-seed-1-comparison.json.gz) pairs those decisions with daily closing stock, accepted supplier orders and lost units from the same world. Add `--json` to inspect the recalculated scores without opening a browser.

Pass a team's captured suite with `python -m backend.reproduce --bundle my-runs.json.gz`. A suite contains `source` (`fixture` or `saved-run`), `scenario_revision`, and `runs`. Each run extends the [single-run input](backend/fixtures/test-6.json) with a shared `world_id` for the underlying scenario/seed demand and a chronological `decisions` list. Include an explicit zero order when an arm decides to hold. The scorer derives the replay from these entries.

For control and context, capture the visible inputs actually passed to the decision at the time: listing stock, observed units sold, pause state, an ordered suffix of that arm's earlier entries, and available record versions. Store explicitly cited references on the decision. The collector's [fixture producer](backend/collect_runs.py) illustrates the exact wire format. The reader checks matched world IDs and decision points, the allowed model-input fields and the arm's prior history. The producer owns the isolation of its actual model calls and must log the actual inputs. Supply a world ID derived from the simulated world before policy actions change observations.

To collect **fresh runs**, supply the simulator owner's Python callable through the separate collector. It receives the registered scenario configuration, seed and arm, and returns one captured run. The team model runner and any credentials it requires are separate prerequisites for this command:

```sh
python -m backend.collect_runs --runner your_module:run_arm --output my-runs.json.gz
```

For the first four-arm run, add `--scenario S3-campaign-transfer --seed 1` to that command. Only those four runs are collected. Omit both flags for the full 60-run suite. To rehearse this path offline and inspect the 2 December SKU C replay:

```sh
python -m backend.collect_runs --fixture --scenario S3-campaign-transfer --seed 1 --output s3-seed-1-fixture.json.gz
python -m backend.reproduce --bundle s3-seed-1-fixture.json.gz --json
```

To exercise the same collector now with synthetic outcomes, use `python -m backend.collect_runs --fixture --output scratch-fixture.json.gz`. Always choose a new output filename. Both compressed and plain JSON are supported.

### Oracle arm

For the registered Stage 1 scenarios, call `policy.oracle.plan_oracle(scenario, world, decision_points)` once per seed with the simulator's complete `makeWorld` output. Pass the same `(ISO date, SKU ID)` decision points used by the other arms, or omit them for daily decisions on every SKU. Use each returned row's `orderQty` on its date and SKU. Give the hidden world only to the oracle. The simulator owns outcomes and fulfilment counts.

The oracle minimizes lost margin, supplier order fees and closing-stock holding costs through the last scored day. It starts with the registered stock, applies the supplier cap per order, posts deliveries at opening after the configured lead time, and honors the simulator's default block on orders and sales during a forced pause. The registered caps fit within the default shop-wide limit. Custom seller settings that tighten these limits require a matching optimizer. S3 ends on 4 December, so a 2 December order for SKU C cannot earn credit for 12.12.

To inspect the decisions from an exported world locally, pipe its JSON array into the CLI. For example, in PowerShell:

```powershell
Get-Content -Raw world.json | python -m policy.oracle --scenario scenarios/S3-campaign-transfer.json
```

## Local development

The development stack was tested with Python 3.14 and Node.js 26. From the repository root, install the dependencies once.

```sh
python3.14 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
npm --prefix frontend ci
```

Start FastAPI in one terminal.

```sh
.venv/bin/uvicorn backend.main:app --reload --reload-dir backend
```

Start Vite in a second terminal.

```sh
npm --prefix frontend run dev -- --host 127.0.0.1
```

Open [the local frontend](http://127.0.0.1:5173). The simulator runs in the browser. FastAPI is optional for the baseline demo. The [API docs](http://127.0.0.1:8000/docs) include the health endpoint.

The health endpoint runs without credentials. For live model calls, set `ILMU_API_KEY` (and optionally `ILMU_API_BASE_URL`, default `https://api.ilmu.ai/v1`, and `ILMU_MODEL`) in the backend process environment. Live reviews use the ILMU API (https://api.ilmu.ai) through its OpenAI-compatible Chat Completions endpoint.

Build the frontend with `npm --prefix frontend run build` for a FastAPI-backed deployment. For static hosting, use `npm --prefix frontend run build:static` with the backend dependencies installed. This exports the example evaluation responses alongside the app.

In **Live comparison**, choose **Steady demand**, **Rising demand** or **Midweek spike** to compare Fixed reorder with Our agent from 1–30 December. Inventory shows the full demand pattern alongside the units each policy sold, held at close and ordered through the selected day. Our agent uses the usual stock calculation at closing time. Its usual estimate averages in-stock sales and probes above recent sellouts. The agent proposes rules from the run’s observed sales, such as the gap between two peaks or the daily sales sequence preceding a particular outcome. It predicts alongside the usual estimate and can switch after at least three scored predictions, including two in-stock days, if its total error is lower. The action log shows the rule, its proposal date, both predictions on each tested date and the resulting stock target. Fixed reorder requests 25 units at a stock position of 10 or less. **Restock settings** lets you select a SKU and set its purchase cost and space per unit, the minimum order, opening cash and warehouse capacity. Both policies pay for accepted orders at close, including the RM3 fee. Sales proceeds become available the next morning. Holding costs are scored separately from the restock cash balance. Choose **+ New pattern** to enter daily buyer counts or download the Excel template. Fill in **Demand** for days 1–30, then choose **Upload Excel** to review or edit the counts. **Save and compare** runs the local simulator and saves the replay in this browser. Previously saved seven-day patterns repeat across the 30 days when opened with the simulator available. Presets and saved results play offline. Scrub the timeline or open **View action log** for a day's evidence. The [presenter script](docs/design-summary.md#live-comparison-judge-walkthrough) includes the steady-demand results.

Open **Model sandbox** from the same page to compare the fixed reorder baseline with a model configured in `frontend/public/model-config.json`. Use **Play replay**, the step and speed selectors, or the day slider to inspect that comparison.

## Run a closing stock review

From the repository root, run `python -m backend.stock_review` for a two-day,
one-SKU fixture. Each line shows the morning receipt, sales, closing stock,
holding cost in RM, policy decision, supplier outcome and fee in RM.

On 2 December, buyers purchase 6 units, leaving 4 units that cost RM0.20 to hold.
The listing stays open and the supplier accepts the authorized 2-unit order for
a fixed RM3 fee. Those 2 units arrive before buyers purchase 6 units the next day.
At that close, the proposed 6-unit order exceeds the seller's 2-unit permission.
Its submission and acceptance fields are null, and the fee is zero.

### Check a live ILMU stock review

Use the Terminal where you exported your `ILMU_API_KEY` (from [ilmu.ai](https://ilmu.ai)). From the integration checkout with the backend environment active, run the following command with an ILMU model ID such as `ilmu-glm-5.3-flash`:

```sh
python -m backend.live_stock_review --model ilmu-glm-5.3-flash > live-stock-review.json
```

The command makes one generation per arm with the same model, prompt and visible-input format. An offline setup review gives both arms a seller's dated minimum order quantity. The context arm retains the Record for the live review. Each request allows up to 1,024 output tokens and disables automatic retries. Both arms use the same ILMU model with JSON output mode.

The report has `status: "completed"` when both proposals pass validation. Each arm reports the API's `response_status`, response ID, actual model, proposal and API-reported input, output and total tokens. The simulator marks each reviewed proposal's `proposal_status` as `accepted` or `rejected`. In either case, `simulated_seller_profit_rm` covers the review day and equals units sold × unit margin less holding cost and restock fees.

If the simulator rejects the control proposal, the command records the reason, runs the context review and exits nonzero. A transport, authentication or quota error stops further requests. The JSON includes diagnostics and any reported usage, and stderr provides operator guidance. Running the command again can incur additional API usage. Offline replay and ordinary tests run without an API key.

## Replay one demand Record and compare full closing-review Runs

Run the following commands from the repository root with the backend dependencies installed.

```sh
python -m backend.memory_outcomes replay --output /tmp/frozen-close.json
python -m backend.memory_outcomes compare --scenario all --output /tmp/simple-memory-runs.json.gz
cmp /tmp/simple-memory-runs.json.gz runs/simple-memory-runs.json.gz
```

The frozen 3 December review sells 6 and has one unit left. A fixture author supplied a validated demand Record for earlier exact sales of 4 and 5. The replay runs the same close twice from isolated SQLite snapshots with the current observation and an empty recent Episode log. Removing only that Record raises the estimate from 5 to 6. Orders change from 4 to 5 with no minimum. With a separately disclosed MOQ of 12, both orders are 12. The optional JSON includes policy proposals, dated observations, full Record versions, explicitly cited IDs and versions, submissions and simulated supplier replies. The replay uses a deterministic offline model and local supplier responses.

The [saved full-Run evidence](runs/simple-memory-runs.json.gz) contains four separately matched pairs executed with the offline fixture model. Each arm starts with empty learned Records and the same stock, permission, prompt, policy, recent-log allowance and buyer schedule. The export records the shared World, its hash, the RM rates, each model call and one completed review per scheduled date. Each `days` entry follows the daily scoring contract. Full-run profit uses fulfilled unit margin less closing holding costs and accepted-restock fees. Stock decision cost includes holding costs, accepted-order fees and lost margin. Daily resolution leaves downtime minutes unknown.

| Simple Scenario | Control profit (RM) | Context profit (RM) | Context minus control (RM) | Observable outcome |
| --- | ---: | ---: | ---: | --- |
| Ordinary demand | 163.80 | 158.85 | −4.95 | Context fulfilled one fewer unit |
| Supplier cap | 539.10 | 539.10 | 0.00 | At the one relevant later review, control repeated the question and context used the cap |
| Guardrail | 44.60 | 44.60 | 0.00 | Both breached at 1/10 on day seven. The day-eight window had no orders |
| MOQ | 69.15 | 69.15 | 0.00 | Control submitted 1 then 12 on day two. Context submitted 12 first |

Ordinary buyers place one-unit orders while the listing is available. In the guardrail fixture a stale listing also accepts an 11-unit opening order when only 10 units are sellable. The seller cancels that whole order. It contributes one failed order and 11 lost units. Nine distinct one-unit orders are fulfilled on that date. The cancellation makes those sales a lower bound on demand. Without an exact demand observation, both arms pause with one unit left and order zero. The listing stays paused for the rest of the Run.

The seller requests a cap check in both the ordinary-demand and supplier-cap fixtures. The seller answers “unknown” in the former and discloses 15 units in the latter. The three-day cap fixture has no complete seven-day window. Question counts pair repeats with later reviews where the same fact was relevant and a dated earlier answer still applied. The export retains original questions, replies, relevance reasons and zero counts.

To run one pair, pass `--scenario simple-ordinary`, `simple-cap`, `simple-guardrail` or `simple-moq`. Adding `--model MODEL_ID` to `compare` makes fresh ILMU API calls for both arms using `ILMU_API_KEY`. These are one-day-lead-time simulations. The registered campaign comparison and its replay are documented separately below.

## Score a single saved run

With FastAPI and Vite running, open [Single-run evaluation](http://127.0.0.1:5173/evaluation).
The screen opens an eight-day Test 6 fixture. Use **Open saved run** to score a
local JSON file, or **Load example** to restore the fixture. Both the example and
uploads use the same scorer without a model or API key.

The [example input](backend/fixtures/test-6.json) is the simulator handoff.
Provide the scenario ID, arm, seed, and one shop-wide outcome per calendar date.
The three registered scenario IDs use their full configured horizon. The reserved
`test-6` fixture uses eight days and the S1 cost and marketplace rules.

| Daily field | Unit |
| --- | --- |
| `total_orders`, `non_fulfilled_orders` | Counts of distinct customer orders, including each multi-unit order once |
| `restock_orders` | Number of supplier orders placed that day |
| `closing_stock_units` | Units held across SKUs at daily close, for the holding cost |
| `lost_units_by_sku` | Lost units by SKU ID, valued at each SKU's configured margin |
| `listing_downtime_minutes` | Sum of unavailable listing minutes across SKUs |

For the example, the expected cost is RM20 for one restock + RM2 for 40 unit-days
+ RM40 lost margin = **RM62**, with two SKU-hours of downtime. On 7 June the
rolling count is 1/10, a breach worth one point. On 8 June it is 0/10. The run
retains its breach. Missing dates or order counts make the run incomplete.

Run the API acceptance tests from the repository root in the backend environment:

```sh
python -m unittest discover -s backend/tests -v
```

## Replay the S3 reorder decision

Open [Campaign decision replay](http://127.0.0.1:5173/evaluation/replay) with the same two development servers. It opens on seed 1, SKU C, 2 December 2026. Switch seeds to inspect a tie or a zero order. Reset returns to the opening decision from the already-loaded data. The included five-seed sample is illustrative.

For the agent handoff, point the backend environment variable `S3_REPLAY_FILE` at a saved JSON file matching the [sample decision slice](backend/fixtures/campaign-replay.json). Use `source: "saved-run"` for actual captured runs. Supply the scenario ID, date, SKU and a decision for each registered arm and seed. Each decision carries:

- `orderQty`, including an explicit zero.
- `available_records`, the ID, version and claim of each record **as supplied at decision time**.
- `cited_records`, the ID and version of each record explicitly cited in that decision. Supply an empty list for no citations.

The browser reads the bundle from `GET /api/evaluation/replay`. Missing decisions appear as integration errors for the affected seed. A citation must match a supplied version in the same decision. The replay needs no model credentials.
