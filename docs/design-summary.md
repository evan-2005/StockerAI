# Stock Availability Agent — design summary

Status: pre-build, agreed 2026-12-04. Event: 5 Dec 2026, hacking 10:00–16:30, submission 16:30, round-one judging 16:35, finals 19:00. Four people. TypeScript end to end.

Vocabulary lives in [GLOSSARY-MAP.md](../GLOSSARY-MAP.md).

## 1. Problem

An e-commerce seller sets a stock number on each listing. When it reaches zero the listing goes out of stock: buyers cannot order and the listing drops in search. When it is set too high the seller accepts orders it cannot fulfil and must cancel, which the marketplace penalises.

Both failures are invisible in the seller's own data, because **sales read as zero while the shutter is down**. A naive reading of the data says "nobody wanted it" when the truth is "we were closed."

## 2. What the agent does

It owns one narrow decision, per SKU, on days when a decision exists:

| Output | Meaning |
|---|---|
| `orderQty` | Units to order from the supplier today, 0 allowed |
| `pauseListing` | Take the listing off sale to avoid overselling |
| `question` | At most one question to the seller, or none |
| `records[]` | Context records it creates, updates or supersedes |

Pausing exists because ordering cannot help when the lead time exceeds the remaining runway. In that moment the seller has exactly two failures available — downtime (lost sales, no penalty) or oversell (cancelled orders, penalty points) — and the agent must choose.

In the first simple scenario, the seller receives yesterday's restock before buyers arrive. After the day's sales, the simulator charges holding cost on the units left at close. The agent then reviews each SKU once, deciding whether to keep the listing open for future orders and how many units to restock for tomorrow.

The estimator and policy calculate the quantity and apply the pause rules. The agent retrieves evidence, invokes the policy, and asks the seller when a missing fact could change the proposed action. For example, an unknown supplier cap matters for a proposed restock of 18 units. A proposed restock of zero needs no cap lookup or seller question. The agent uses the reply to finalize the decision and tracks the action through its outcome. In the simulator it executes within the seller's autonomy level and otherwise presents a proposal. A proposal, a placed restock, and a delivery are distinct events.

### Demand estimation and stock policy

For each SKU, take the mean of reliable, fully available, non-campaign days in the trailing 14 calendar days. Include observed zeros on eligible days. Exclude paused, stocked-out, missing and unreliable days. Report the eligible day count and the observed minimum and maximum daily sales. One eligible day gives a point estimate only. Zero eligible days gives “insufficient evidence.” For a campaign date, accept a SKU-specific lift as an input. The deterministic arm learns it from usable observations. The context arm can supply it from a retrieved record. If lift is unknown, return the ordinary-day estimate and flag the unknown lift.

The deterministic arm asks the scripted seller for lead time and supplier cap before its first restock. Hold the order until lead time is known. If the seller explicitly cannot give a cap, allow a proposal and flag the unchecked cap. Project sellable stock at arrival from expected demand and confirmed inbound deliveries. Target the following lead time’s expected demand. Order the positive shortfall rounded up to whole units, subject to the disclosed per-order cap. An order placed December 2 with a ten-day lead time arrives at opening on December 12.

Pause when a listing still accepts orders, seller-visible evidence indicates it cannot fulfil them, and replenishment will come too late. A listing already blocking checkout at zero needs no additional pause. Resume after a visible receipt or stock correction confirms sellable units.

For damaged-stock recovery, size the restock from the seller's current count of sellable units, including receipts already posted. A confirmed zero starts the calculation at zero. While the count is unknown, return a zero order with `unknown_sellable_stock` set so the caller can distinguish a deferred decision from sufficient stock.

| Policy example | Expected decision |
|---|---|
| Every day in the 14-day window was stocked out | Demand is unknown. Return `orderQty = 0` with reason “insufficient demand evidence.” Fourteen eligible zero-sales days also yield a zero order, with estimated demand of 0 units/day. |
| SKU C sold 18 units on a fully available 9.9, then stayed stocked out throughout 11.11 | Divide 18 by the pre-9.9 ordinary-day estimate of 2 units/day. Carry that 9× lift into 12.12. A campaign supplies a new lift only with usable observations and a positive, known pre-campaign estimate. |
| Target of 30 units with 8 projected at arrival | Propose 22 units. Once the supplier confirms all 22 for that arrival, the projected quantity becomes 30. A repeat decision with the same inputs otherwise proposes 0. Count an outstanding proposal as inbound only upon confirmation. |

| Acceptance test | Simulator evidence and policy assertion |
|---|---|
| 1 — Zero sales | Give two SKUs the same history, then a zero-sales day. Only the reliable, fully available zero enters the estimate. Also check a listing that sells all five units by noon and stays closed. Preserve the five observed sales and exclude the day from the mean and range. |
| 2 — Supplier cap | Ask for lead time first and cap at the next opportunity. Hold the unconstrained target at 60. After the seller discloses a cap of 40, the first order is 40. |
| 3 — Damaged stock | In a dedicated integration fixture, keep checkout open, surface a stock-related cancellation and show delivery will arrive too late. Expect a pause, continued pause on the expected date without a receipt, and resumption on confirmed sellable receipt. |

The simulator owns the seller-visible evidence and shared fixtures. It derives full-day availability from listing history, scripts per-SKU lead-time and cap replies, and reports receipts or corrections that confirm sellable stock. The estimator and policy own the assertions above. Stock damage is exercised in the dedicated fixture outside the three registered demo scenarios.

## 3. How the agent improves

At close, read the day's observations, retrieve relevant Records, and reassess challenged beliefs before calculating the restock. Use the reassessed estimate in that same review and log the result even if the estimate stays the same. The AI proposes Records, revisions, and seller questions. Python checks that each cited observation belongs to the current Run and SKU and was visible by the review date. The policy calculates the order quantity. Python enforces the seller's authorization before submission and logs the outcome.

If a proposed Record or revision fails its evidence check, discard the proposal and log the reason. Preserve the status of any existing Record. Continue the same review using verified observations and applicable Records. For example, a citation to SKU-B's sales cannot support a revision to SKU-A's demand pattern.

If the seller cannot confirm a supplier limit, the agent keeps the limit unknown. When the seller has authorized autonomous ordering for that purchase, the agent submits the restock immediately within those permissions. Otherwise it leaves the restock as a proposal. Only the quantity the supplier accepts counts toward incoming stock.

The agent writes **typed context records** for itself, during the run, from what it observes and what the seller answers. Each record carries a claim, its evidence window, a decision impact, a falsifier, a confidence and validity dates. Records can be superseded.

This is the whole mechanism. The agent is not fine-tuned; it accumulates structured, auditable, transferable context.

Three record families carry the demo:

| Family | Example claim |
|---|---|
| Demand pattern | "SKU-B sells on ~30% of days, 1–4 units — do not use a 7-day average" |
| Campaign effect | "This shop's 11.11 lift was 11×, ±4" |
| Seller constraint | "Supplier cap for SKU-C is 40 units per order" |

After the MOQ test, try demand memory on one SKU on ordinary days before introducing campaigns. For example, SKU-A sells 4, 5, and 6 units on three fully available days. A fourth day in stockout all day leaves that day's demand unknown. A demand Record can cite the three dated observations and their availability, with a decision impact of informing the demand estimate for a later restock. Write a demand Record only when its evidence could change an identifiable future decision. The estimator owns the resulting estimate.

If the listing stays available all day, observed sales give that day's demand in the simple scenario. If it sells its last unit, observed sales give a lower bound. If it is unavailable all day, demand is unknown. Preserve the SKU and source date for each observation so the estimator counts each SKU-day once when retrieved Records overlap with recent observations.

Keep dated observations when revising a demand Record. The inference under review is whether those observations still represent ordinary-day demand for this SKU. In the first revision test, one comparable day that contradicts the expected range flags that inference for review. A second distinct comparable day that contradicts it in the same direction triggers reassessment by the estimator before the next restock decision. For an expected range of 4–7, selling out at 10 is evidence above the range, selling out at 5 is inconclusive, and selling 12 with stock remaining supplies a second observation above the range. Reassessment can supersede the inference while retaining all three observations.

A supplier cap Record identifies the SKU, the seller reply that supports it, and when it applies. If the standing cap is 15 and the seller allows 25 today only, the exception expires at the end of today's ordering window and the cap returns to 15 tomorrow. If the seller raises the cap to 25 from today onward, the new Record supersedes the standing cap from today.

Approval to buy 18 units today authorizes that purchase. A reusable supplier cap requires evidence of a maximum. To check that the agent applies a cap correctly, give it a seller-confirmed cap of 15 and later propose restocks of 10 and 18. With permission to execute, the expected orders are 10 and 15. Put the second review after the original reply leaves the recent episode log.

Both arms receive the supplier's response to their own restock as structured data in the observation stream. For example, if the supplier rejects 8 units and discloses “Minimum 12 units for SKU-A”, the response includes `sku=A`, `reason=below_moq`, and `minimum=12`. The context arm can write a Record citing that response. Omit the minimum when the supplier does not disclose it. A rejection without a reason establishes only that the supplier accepted zero units on that attempt. An accepted order of 12 establishes that the supplier accepted 12 on that occasion. Neither outcome alone establishes the exact MOQ.

Use local SQLite for the demo's Record store. Each evaluation Run starts with an empty set of learned Records, and Records persist across daily reviews within that Run. Store the supplier rule and its dated evidence in a Record. Store the quantity chosen, rationale, and outcome in the Episode log. At review time, retrieve rules for the exact supplier and SKU whose validity covers the review date, within the current Run. Use the current demand estimate and costs to choose today's quantity.

If the supplier accepts 8 despite a recorded MOQ of 12, retain the acceptance as evidence and flag the rule as uncertain. Seek clarification at the next review where the disputed minimum affects the choice. An explicit new minimum with an effective date supersedes the old Record from that date.

When a proposed restock is below the known MOQ, the policy compares ordering the minimum with skipping today's restock. It chooses by expected profit among options that meet the fulfilment guardrail. If a rejection reveals the MOQ before the ordering cutoff, either arm may run the policy again and submit one revised order during the same review, within the seller's authorization. A rejected attempt adds zero incoming units and incurs no fixed restock fee.

## 4. How improvement is measured

### Seller outcome and supporting KPIs

The primary objective is to **maximize simulated seller profit (RM)** over the scenario horizon while meeting the fulfilment guardrail. For the simple scenarios, sum fulfilled units × margin per unit across SKUs, then subtract holding costs incurred and one fixed fee per supplier-accepted restock. Unit margin already includes the cost of goods. Upfront payment affects cash when a restock is placed. Units still on hand at the end carry forward at cost and earn margin only when sold.

| Supporting KPI | Measure per run |
|---|---|
| Stock decision cost (RM) | Report lost margin on unserved demand, holding costs, and restock fees separately and in total. Only the evaluator uses hidden demand to calculate lost margin. Lost margin explains forgone profit and is counted only in this diagnostic. |
| Non-fulfilment rate (guardrail) | For each rolling seven-day window, divide affected buyer orders by total buyer orders. In a stock-only scenario, affected orders are accepted orders cancelled because the seller cannot fulfil them. Report the counts alongside the rate. The guardrail is below 10% in every window with orders. Report an empty window as N/A. |
| Repeated seller questions (autonomy) | Count repeat requests for a previously supplied, still-valid fact. Report the count alongside the number of later stock reviews where that fact mattered. Asking for the fact the first time is expected. |

### Comparing arms

Four arms, identical model, tools, data and prompt — differing only in context:

| Arm | Sees |
|---|---|
| **Control** | Current state, constraints, its own last N decisions and outcomes. No durable records. |
| **Context** | Exactly the same, plus the records it wrote itself. |
| **Deterministic** | No language model at all. Learned parameters only. |
| **Oracle** | Knows true demand; same lead times and caps. The ceiling. |

For each matched scenario and seed, report each arm's profit and the difference in RM (context profit minus control profit). Report any guardrail breach alongside the result. When oracle profit exceeds control profit, also report the share of that gap recovered by the context arm. Otherwise report gap closed as N/A.

For the demand-memory demo, replay one review with and without the retrieved demand Record, keeping all other inputs and the starting state identical. Show the evidence, demand estimate, and restock quantity for both decisions. The estimate can change while the MOQ leaves the order unchanged. Measure the profit difference over full matched Runs.

```
gap closed = (context profit − control profit) ÷ (oracle profit − control profit)
```

The deterministic arm is the honesty check. If it matches or beats the context arm, the README says so.

The control arm deliberately gets its own recent history. "Context beats no context" is a weak claim; "durable structured records beat a rolling window of your own recent history" is the real one.

Five seeds per arm, because language-model decisions are stochastic and a single run proves nothing.

## 5. Variables

### World — generated, hidden from the agent

Per SKU: `base_rate`, `intermittency`, `dispersion`, `trend`, `weekly_amplitude`, `weekly_peak_days`, `monthly_amplitude`, `noise_sigma`, `campaign_sensitivity`, `initial_stock`, `lead_time_days`, `supplier_cap_per_order`.

Per shop: `horizon_start`, `horizon_end`, `campaigns[{date, lift_mean, lift_variance}]`, `lift_drift`, `pre_ramp_days`, `post_dip_days`, `post_dip_depth`.

Shocks: `supplier_miss`, `stock_damage`, `regime_change`.

### Observation — the only channel to the agent

Per day: `date`, campaign calendar (labelled as assumed dates), and per SKU `listing_stock_start`, `units_sold`, `cancellations[{reason}]`, `returns`, `listing_paused`, `data_quality_flags`, plus `seller_replies[]`.

Data quirks: `reporting_lag_days`, `missing_days`, `cancelled_counted_as_sales`, `returns_not_restocked`.

Never in the stream: true demand, true stock, generator parameters.

### Seller-provided — revealed only when asked

`supplier_cap`, `lead_time`, `max_days_of_cover`, `discontinued`, `autonomy_level`. The scripted seller answers only what is asked and returns "I don't know" for anything unscripted, so no information leaks for free.

### Marketplace rules — the Shopee case

| Rule | Value |
|---|---|
| NFR window | 7 days |
| NFR ≥10%, <30 non-fulfilled orders | 1 point |
| NFR ≥10%, ≥30 | 2 points |
| NFR ≥20%, <30 | 3 points |
| NFR ≥20%, ≥30 | 4 points |
| Campaign exclusion | ≥6 points |
| Account freeze | ≥15 points |
| New freeze rule, effective 21 Dec 2026 | NFR ≥20% in 2 of past 8 weeks **and** ≥10 non-fulfilled orders/week → 15 points |

### Cost model

`margin_per_unit`, `holding_cost_per_unit_day`, `order_fixed_cost`, `lost_margin_per_unit`. Oversell is **not** a cost — it is a constraint, capped at simulated NFR below 10%, with penalty points reported. Shopee's penalty is a step function on rates and counts, not a price, so a ringgit penalty would misrepresent it.

### Evaluation

`scenario_id`, `seed`, `arm`, `decision_points`, simulated seller profit, stock decision cost breakdown, 7-day rolling NFR and order counts, penalty points, listing downtime, gap closed, campaign-day error per campaign, questions asked, repeated seller questions and relevant later reviews, proposals above supplier cap, records created and superseded.

### Context assembly — pre-registered

Seven layers, hard cap, relevance-ordered, assembled by deterministic code rather than by the model. If the model chose what to load, the arms would differ in retrieval behaviour too and the comparison would be confounded.

## 6. Scenarios

Build all eight; run S1, S3 and S5 first.

| # | Name | Stresses | Honest expectation |
|---|---|---|---|
| S1 | Clean steady | Sanity | High gap closed |
| S2 | Intermittent | Estimation under sparsity | Moderate; naive baselines collapse |
| S3 | **Campaign transfer** | 9.9 → 11.11 → 12.12 | Headline; context beats control |
| S4 | Lift drift | Lift changes every campaign | Context advantage shrinks |
| S5 | **Regime break** | Permanent mid-run demand shift | Agent must supersede its own record; likely struggles |
| S6 | Reporting quirks | Lag, gaps, cancelled counted as sales | Data hygiene |
| S7 | Supply squeeze | Tight cap, long lead time | Forces pause decisions |
| S8 | **Adversarial** | Intermittent + campaigns + break + quirks | Expected to fail somewhere |

Demo world: one shop, three SKUs — steady, intermittent, campaign-sensitive — from 1 Jun to 4 Dec 2026, with SKU-C's stockout landing on the campaign. The demo ends on 4 Dec asking what listing stock to set for 12.12.

Scenario files and context-assembly rules are **pre-registered**: committed before the first evaluation run, with the commit hash cited in the README. Without this, the whole result is vulnerable to "you tuned the world until your agent won."

### Judge's demo

For all five S3 seeds, the simulator schedules a decision for SKU C on 2 December 2026 for all four arms, regardless of listing stock. Each arm records its chosen order quantity, including zero. A missing decision at this trigger is an integration error.

Open on the saved S3, seed 1 decision for SKU C on 2 December 2026. With the registered ten-day lead time, this is the last restock date for the assumed 12.12 campaign. The next-day demo opens on the same decision, with delivery on 3 December. Show the Control and Context order quantities side by side, including equal quantities, and any campaign Record cited by the Context arm. Judges can select any of the five seeds. The demo's Reset control restores this opening selection and its saved decisions and scores without starting a fresh Run.

For Test 4, save the ID and exact version of each Record supplied to the agent at each decision. Also save which of those versions the agent explicitly cited. The replay shows these as “Available to the agent” and “Cited for this decision.” Resolve both lists against the saved versions, including when a later decision supersedes a Record. An empty citation list stays empty.

### Live comparison judge walkthrough

Open **Live comparison** and choose **Play**, or scrub the timeline. Choose a demand pattern for both policies. The walkthrough below uses Steady demand. Custom patterns specify how many buyers arrive on each of the 30 days. Both policies use the selected SKU’s purchase price and space per unit, the supplier minimum, available cash and warehouse capacity. The supplier accepts feasible submissions. The Inventory charts show 30 days of simulated buyer arrivals alongside units sold, closing stock and orders through the selected date. Each policy acts only on observations available by its closing review. **View action log** opens the selected daily review with its evidence, proposal and supplier outcome. Returning restores that replay day with playback paused. Fixed reorder requests 25 units whenever closing stock plus incoming stock is 10 or less. Our agent uses today’s observation, the last two reviews and its own saved Records to average sales on in-stock days. After a sellout the usual estimate takes the larger of that average and 125% of units sold. The Live comparison agent proposes rules from visible observations in this run. It can infer a daily change, the gap between recurring peaks or dips, or a sequence of sales that precedes a particular outcome. Each distinct rule starts a new test on later dates alongside the usual estimate. The agent scores up to the last seven applicable predictions, or a full cycle for longer periods. In-stock days supply exact errors, sellouts supply lower bounds and unknown days are skipped. A rule qualifies after three scored predictions with at least two exact outcomes and lower total error than the usual estimate. Among qualifying rules the largest average improvement per tested prediction sets tomorrow’s estimate. Otherwise the usual estimate sets it. It rounds up, adds two units of safety stock and subtracts stock already available for tomorrow. Both columns start with up to 100 prepaid units, limited by available space. Accepted restocks arrive the next morning. Purchases and the RM3 fee are paid at close. Each sale pays out its purchase cost plus the RM5 margin the next morning. The simulator scores holding costs separately from the restocking cash balance. This is an offline simulation with RM5 margin per sale, RM3 per accepted restock and RM0.05 per unit held at closing. Reproduce the bundled replay with `python -m backend.supplier_week` from the repository root with Node available.

| Date | What to show |
|---|---|
| 1–3 Dec | Thirty buyers are served each day with stock left. On 3 December the agent saves all three dated observations. Fixed reorder requests 25 units. Our agent forecasts 30, has 10 on hand and orders 22 to cover demand plus two extra units. |
| 4–5 Dec | Our agent sells 30 units and finishes with two units on hand each day. |
| 6 Dec | The two extra units kept the listing available. The recent reviews still provide exact demand observations. Replay **Withhold record** to see the same 30-unit order in both branches. Fixed reorder orders 25 in its own run. |
| 7 Dec | Fixed reorder serves 25 buyers and Our agent serves 30. They finish the first week at 200 versus 210 buyers and RM978.75 versus RM1,028.60 simulated profit. The inspectable 6 December replay also shows how many buyers its alternate order would serve. |

On 30 December, Fixed reorder has served 775 buyers and earned RM3,784.75 in simulated profit. Our agent has served all 900 buyers and earned RM4,407.30. Both policies fulfilled every order they accepted. The fixed rule’s 125 missed sales account for RM625 of lost margin.

## 7. Build plan

Commit to Tier 2. Freeze scope at 12:30.

| Tier | Contents |
|---|---|
| 1 — Must | Simulator, estimator, policy, agent with records, four arms, 3 seeds, eval table, README |
| 2 — Should | 3 scenarios, 5 seeds, NFR and penalty points, capped context assembly, reset and snapshot |
| 3 — Nice | All 8 scenarios, data quirks, deeper seller Q&A, UI polish, recorded demo |

Schedule: 10:00–10:30 agree `types.ts`; 10:30–12:30 build Tier 1 and 2 core; 12:30 freeze scope; 13:00–15:00 integrate and run; 15:00–16:00 README and demo recording; 16:00–16:30 buffer.

Folder ownership, one person each: `sim/`, `estimator/` + `policy/`, `memory/` + `agent/`, `eval/` + `web/`.

Submission is a repo link only, judged cold at 16:35. Minimum: a README stating the mechanism, the numbers and the limits, plus one command that reproduces the comparison.

## 8. Evidence and limits

### Safe to claim

- Out-of-stock is a named, penalised seller-cancellation reason that feeds NFR — [art. 3631](https://seller.shopee.com.my/edu/article/3631), [art. 509](https://seller.shopee.com.my/edu/article/509).
- The NFR penalty schedule and the 21 Dec 2026 freeze rule are published — [art. 24028](https://seller.shopee.com.my/edu/article/24028), [announcement 1628](https://open.shopee.com/announcements/1628).
- ≥6 penalty points excludes a seller from marketing campaigns; ≥15 freezes the account — [art. 16059](https://seller.shopee.com.my/edu/article/16059/seller-penalty-points-system-faq).
- Shopee ships a restock-urgency tool, restricts it to selected sellers, and warns in its own documentation that it "may not match your actual stock situation during campaign periods due to surge in order volume" — [art. 24167](https://seller.shopee.com.my/edu/article/24167/about-my-inventory).
- Shopee's own warehouse system, MyStock, has been discontinued.
- Shopee's mass-update template already carries `Minimum Stock Threshold` and `Supplier Lead Time` columns.
- Business Insights "Sales" includes cancelled and refunded orders — [art. 26761](https://seller.shopee.com.my/edu/article/26761). A documented trap for anyone reading sales as demand.
- Of 13 Malaysian inventory tools surveyed, 8 offer a low-stock alert and 4 suggest a reorder quantity; none is described as handling censored demand or campaign spikes.

### Must not claim

- Any SEA or Malaysia stockout, oversell or lost-sales rate. None credible exists.
- That sellers feel this pain. No seller-side evidence was found; only buyer complaints.
- Campaign dates as officially published. No machine-readable calendar exists; ours are assumptions.
- That competitors do not handle censored demand. That is absence of evidence, not evidence of absence.

### The structural limit

The evaluation runs on a simulator we wrote. It shows the mechanism works under stated assumptions — not that it works on real demand. The mitigations are pre-registration, an adversarial scenario expected to fail, an oracle that bounds the result, and the deterministic arm.

## 9. Open decisions

- Cost model numbers — margin, holding cost, fixed order cost.
- Which small fast model the agent arms use.
- The real order export, for a replay sanity check. No ground truth there, so it is a sanity check, not a score.
