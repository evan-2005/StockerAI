# Build Harness

The language of the simulator, the evaluation and the comparison between policies. These terms describe the machinery, not the shop it simulates.

## World

**Simulator**:
The code that advances a **World** one day at a time and emits an **Observation stream**.
_Avoid_: Environment, engine, sim

**World**:
A simulated shop with hidden **True demand**, hidden stock and a fixed **Horizon**. It exists to be scored against and is never visible to an agent.
_Avoid_: Environment, scenario, shop

**Horizon**:
The fixed date range over which a **World** runs.
_Avoid_: Period, window, timeline

**True demand**:
The units buyers would have ordered on a day had the listing been available. Never exposed to an agent.
_Avoid_: Real demand, latent demand, actual demand

**Exogenous shock**:
An event a **World** injects regardless of agent behaviour, such as a missed supplier delivery or damaged stock.
_Avoid_: Random event, disturbance, noise

**Data quirk**:
A systematic distortion in the **Observation stream**, such as reporting lag, missing days, or cancelled orders counted as sales.
_Avoid_: Noise, bug, artifact

## Evaluation

**Scenario**:
One configured **World**, defined by a committed file of generator settings.
_Avoid_: Case, config, setup

**Scenario suite**:
The fixed set of **Scenario**s that any reported result must cover in full.
_Avoid_: Test set, benchmark, corpus

**Seed**:
The value that reproduces the simulated conditions of a **Scenario** across **Arms**. A fresh **Run** can produce different model decisions with the same seed.
_Avoid_: Trial, replication, sample

**Run**:
One execution of one **Arm** on one **Scenario** with one **Seed**, producing a cost and a decision log.
_Avoid_: Trial, execution, experiment

**Reproduce the comparison**:
Recalculate the published scores from the saved decisions and simulator outcomes of each **Run**, then display the comparison. The judge can do this with one command and no API key. Generating fresh decisions is a separate operation.

**Arm**:
One policy evaluated across every **Scenario** and **Seed**. Results are only ever compared between arms.
_Avoid_: Variant, treatment, condition

**Fixed reorder rule**:
A policy that requests a fixed quantity when the units on hand plus the units already on order fall to or below a preset threshold.

**Control arm**:
The **Arm** that sees current state, constraints and its own **Episode log**, but no **Record**.
_Avoid_: Baseline agent, cold agent, arm A

**Context arm**:
The **Arm** identical to the **Control arm** except that it also reads the **Record**s it wrote itself.
_Avoid_: Trained agent, warm agent, arm B

**Deterministic arm**:
The **Arm** with no language model, deciding from learned parameters alone.
_Avoid_: Rule-based arm, heuristic arm, arm C

**Oracle arm**:
The **Arm** that knows **True demand** but faces the same lead times and caps. The performance ceiling.
_Avoid_: Perfect agent, upper bound, arm D

**Daily order counts**:
For each **Arm** and date in a **Run**, the **Simulator** supplies the evaluator with the shop-wide total number of orders and the number of those orders that qualify as non-fulfilled. Each order counts once, regardless of how many units it contains. For the seven-day non-fulfilment rate, sum each count over the window, then divide the non-fulfilled total by the order total.

Record counts and costs from day one. For the first six days of the **Horizon**, display `Awaiting full window`. Start scoring NFR on day seven using that date and the six preceding calendar dates. For a 1 June start, the 7 June score covers 1–7 June and the 8 June score covers 2–8 June.

When all seven dates are present and total orders are zero, report `N/A — no orders`. This window causes no breach. Zero non-fulfilled orders with a positive order total yields 0%. Listing downtime and lost margin are evaluated in either case.

**Peak seven-day penalty**:
The highest scenario penalty tier reached in any scored seven-day window of a **Run**, expressed in points. Report the first window-ending date that reaches the peak. Overlapping windows can contain the same orders, so their point values do not accumulate toward campaign exclusion or account freeze.

**Eligible run**:
A complete **Run** whose non-fulfilment rate stays below 10% in every scored seven-day window. A rate of 10% or higher in any window disqualifies that run from winning for its **Scenario** and **Seed**. Its cost remains visible alongside the breach.

**Incomplete run**:
A saved **Run** missing daily order counts for any date in its **Horizon**. Report `Incomplete` with the affected arm and missing dates. Exclude this run from comparisons that require it and keep all seeds visible.

**Matched-seed comparison**:
Compare the **Context arm** and **Control arm** for the same **Scenario** and **Seed**. If either run is incomplete, report the pair as incomplete. For a complete pair, a breach by either arm counts once as a breach; identify each breaching arm. When both runs are eligible, the lower cost wins and equal costs tie. Show the outcome for all five seeds.

**Gap closed**:
The share of the cost difference between the **Control arm** and the **Oracle arm** recovered by the **Context arm**. For each **Scenario**, sum each arm's costs over the same **Seeds**, including a seed only when all three runs are eligible. Compute `(control total − context total) / (control total − oracle total)` and report the percentage alongside the number of contributing seeds out of five. Show `N/A` for a zero denominator (including no eligible seeds). Preserve negative results.
_Avoid_: Improvement, accuracy gain, lift

**Pre-registration**:
Committing the **Scenario** and **Context assembly** definitions before the first evaluation **Run**, and citing that commit in the report.
_Avoid_: Locking, freezing, commitment

## Agent interface

**Observation stream**:
The per-day record of what a **World** reveals. The only channel between the **Simulator** and an agent.
_Avoid_: Data feed, input, telemetry

**Trigger**:
A deterministic rule that creates a **Decision point**.
_Avoid_: Hook, event, condition

**Decision point**:
A day on which a **Trigger** fires and every **Arm** is invoked. Identical across arms by construction.
_Avoid_: Step, tick, decision day

**Episode log**:
An agent's own recent decisions and their outcomes, given to every **Arm**.
_Avoid_: History, memory, transcript

**Context assembly**:
The deterministic code that builds the block an agent reads, from the record store and the current state.
_Avoid_: Prompt building, retrieval, context window

**Snapshot**:
A restorable copy of the record store as of a given day.
_Avoid_: Checkpoint, backup, save state

**Reset**:
Restoring the record store to a **Snapshot** so a **Run** can be replayed.
_Avoid_: Rewind, restart, clear
