# Reproduce the Stock Availability Agent evaluation and replay the campaign decision

## Problem Statement

A judge needs to tell whether a shop's saved campaign records helped its agent make a better stock decision. One attractive reorder or a low cost can be misleading. The agent could have breached the seller's fulfilment limit, the evidence could have changed since the decision, or the example could be an unusually good seed.

## Solution

One documented command recalculates the scores from saved decisions and simulator outcomes and opens a side-by-side demo without an API key. A separate command collects fresh runs. The opening screen shows the 2 December stock review for SKU C. The judge can inspect the evidence available at decision time and see how representative the example is across five seeds.

## User Stories

1. As a judge, I want to reproduce the published scores from saved inputs so that I can verify the comparison without calling a model.
2. As a judge, I want a fixed opening case so that the example is selected independently of the winner.
3. As a seller, I want to compare the actual reorder quantities, including zero, so that I can see whether memory changed the decision.
4. As a seller, I want to distinguish evidence supplied to the agent from evidence it explicitly cited so that I can inspect its stated justification.
5. As a judge, I want the original version of each record so that a later revision cannot change a replay.
6. As a judge, I want all five seed outcomes, costs and eligibility statuses so that ties, losses, breaches and missing data are visible.
7. As a judge, I want the deterministic and oracle results alongside the two model-backed arms so that I can compare against a simple policy and a performance ceiling.
8. As an evaluator, I want daily shop-wide order counts so that a multi-unit order counts once in the non-fulfilment rate (NFR).
9. As an evaluator, I want missing dates identified so that an incomplete trace cannot appear to have achieved a low cost within the limit.
10. As a judge, I want the number of eligible seeds beside gap closed so that I know which comparisons contributed.
11. As a presenter, I want to switch seeds and reset to the original saved decision so that I can answer a judge's question and resume the demo.

## Implementation Decisions

- Use the team's FastAPI backend and React frontend. The judge's command and screen use the same scoring results. Document prerequisites, the reproduction command, the fresh-run command and the scenario revision used.
- Evaluate S1, S3 and S5 with five matched seeds per scenario and four arms: control, context, deterministic and oracle. Match world conditions and decision dates across arms. Preserve each arm's own actions, observations and outcomes.
- The simulator supplies total orders and qualifying non-fulfilled orders per run and calendar date. The two policy owners supply their decisions. The agent owner includes the exact record IDs and versions supplied and the subset explicitly cited. The evaluator uses simulator outcomes to score decisions after the fact.
- In S3 every arm records a decision for SKU C on 2 December 2026 for every seed. Zero is a valid order. A missing decision is an integration error. Open and reset on S3, seed 1, SKU C, 2 December. Offer all five seeds. Show control and context decisions even when they agree.
- Record cost and counts from day one. Calculate seven-day NFR by dividing the sum of qualifying non-fulfilled orders by the sum of total orders. For days 1–6 show “Awaiting full window.” For a complete seven-day window with no orders show “N/A — no orders.” Neither state alone constitutes a breach.
- A scored window at or above 10% NFR makes the run ineligible to win. Show its cost and breach. Report the highest configured penalty tier and the first window-ending date on which it occurred. Overlapping windows do not accumulate points. Report order costs, holding costs, lost margin and listing downtime alongside fulfilment outcomes.
- Report a missing date as “Incomplete” with arm and date. For each control/context pair, show incomplete if either run is incomplete, otherwise breach if either breached, otherwise the lower-cost arm wins and equal costs tie. Count each seed once and identify every breaching arm.
- For each scenario, sum costs over seeds where control, context and oracle are all complete and eligible. Gap closed is (control total − context total) divided by (control total − oracle total). Show eligible coverage out of five, preserve negative results, and show N/A for a zero denominator or no eligible seeds.

## Testing Decisions

Use the public reproduction workflow as the main test boundary. Feed it saved traces with hand-calculated outcomes and assert the resulting scores and visible decisions. Use the three committed scenario definitions as fixtures for integration. The existing API health check verifies connectivity only.

- **Test 4 — campaign transfer.** Compare all arms on matched seeds. Verify that the control receives its own recent history and the context arm can also see its own saved records. Confirm that hidden demand never enters either agent's inputs. Inspect the 2 December decision for every arm and seed. Show only explicitly cited versions as cited, including an empty list. A tie or worse outcome for context is a valid experimental result.
- **Test 6 — scoring.** Check zero orders, zero non-fulfilled orders with positive volume, a missing date, and an order falling out of the window on day 8. Hand-check just below and exactly at 10% and 20% NFR, with 29 and 30 qualifying non-fulfilled orders at each tier. Verify the earliest peak date and the behavior of overlapping breach windows.
- **Scoreboard fixtures.** Cover a complete tie, an arm that costs less and breaches, both arms breaching, and an incomplete pair. With eligible totals of RM500 control, RM440 context and RM400 oracle across four seeds, expect 60% gap closed and coverage of four out of five. Also exercise a negative result and a zero denominator.
- **Replay and reset.** Run the judge's command without an API key. Switch seeds and reset. Check that the original decision, record versions and scores return. Repeat reproduction with the same saved inputs and compare the scores.

## Out of Scope

The simulator, estimator, deterministic policy and model-backed agent are supplied by their respective owners. The evaluation does not extend the registered horizon past 4 December. December 12 fulfilment, cash outcomes and cumulative marketplace sanctions are outside the measured results.

## Further Notes

Under the agent demo's next-day delivery rule a 2 December restock arrives before sales on 3 December. An 11 December restock could arrive on 12 December, beyond the 4 December scoring horizon. The original registered comparison uses a ten-day lead time for SKU C. Both replay the same 2 December review after the forced November stockout.
