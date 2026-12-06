# Scenarios — stage 1

Pre-registered. Commit these files **before any evaluation code exists**, and cite the commit hash in the README. This is the defence against "you tuned the world until your agent won."

This file supersedes the variable list in [design-summary.md](../docs/design-summary.md) §5, which was the full design. Stage 1 is deliberately smaller.

## Working assumptions for the agent demo

These assumptions apply to every SKU and are known to both the control and context arms from the start.

| Aspect | Fixed assumption |
|---|---|
| Goods | The seller buys finished goods ready for resale. |
| Supplier location | The supplier is in Malaysia. |
| Payment | The seller pays the supplier in full when placing a restock, before delivery. |
| Funding | The seller uses its own cash and has enough to fund the restocks considered in the scenario. |
| Supplier-to-seller lead time | A restock placed on day D reaches the seller and becomes sellable before buyers can order on day D+1. |

In the first planned supplier scenario, the only supplier quantity constraint is a per-SKU minimum order quantity (MOQ). For example, with an MOQ of 12, the seller may skip the restock or buy any whole quantity from 12 upward, including 13. The control and context arms learn the minimum from visible evidence. The separate supplier-cap test uses a maximum disclosed by the seller.

The committed scenario files and SKU table below still describe the original 5-, 7-, and 10-day lead times. A run using those files evaluates the original timing. In S3, the horizon ends on 4 December, so the 12 December decision is a planning example unless the scenario is extended.

### 30-day comparison for the seller demo

Compare the fixed reorder rule and the agent over the same 30 days, with the same starting stock, buyer arrivals and supplier terms. Show buyers served first and cumulative simulated seller profit in RM beside it. Each buyer in this demo requests one unit. The agent uses the usual stock calculation, with today’s observation and its two previous reviews visible at each close. For Live comparison, the agent uses dated visible sales from this run to propose rules and tests them against the usual estimate on subsequent observations. Show the dates used for the chosen estimate alongside any earlier evidence retrieved from a Record.

To show what the agent learned, save the state of a later stock review where an earlier demand Record is relevant. Replay that review with and without the Record, keeping stock, recent observations and supplier terms identical. Show the evidence, the accepted restock quantity and how many of the next morning’s buyers each quantity serves. Report a tie when both quantities serve the same number of buyers.

### Campaign orders awaiting shipment

These planning examples use the one-day inbound lead time. For each accepted order, use its Ship By deadline. Assuming a blanket two- or three-day grace period for 11.11 or 12.12 could leave an order open but already late. [Shopee Malaysia shipping guidance](https://help.shopee.com.my/portal/4/article/78776) · [Shopee Malaysia cancellation guidance](https://help.shopee.com.my/portal/4/article/78733)

| Situation | How the agent should interpret it |
|---|---|
| On 11 November the listing shows zero all day. | Buyers cannot place new orders. Zero observed sales leave demand unknown. Any orders accepted earlier still need to be fulfilled. |
| A buyer orders on 12 December. One unit is due from the supplier on 13 December morning, ahead of a courier pickup within the order’s Ship By deadline. | Reserve that unit for the accepted order. If the seller hands it over at that pickup, shipment is on time even if the buyer receives it two or three days after purchase. |
| The same unit arrives after the last pickup that meets the deadline. | Flag the order as at risk of late shipment. Record a cancellation only when the seller or marketplace actually cancels it. |

Before offering more units, reserve stock for accepted orders first. Count incoming units toward an order only when there is time to receive, pack and hand them to the courier by its deadline.

## Stage-1 variable set

### World — hidden from the agent

Per SKU:

| Variable | Meaning |
|---|---|
| `demand_probability` | Probability a day has any demand at all. 1.0 = every day. |
| `mean_when_demand` | Mean units on a day that has demand. Expected daily demand is the product of the two. |
| `campaign_sensitivity` | How much the SKU responds to a campaign. 0 ignores it, 1 takes the full lift. |
| `lead_time_days` | Fixed days between ordering and units becoming sellable. |
| `initial_stock` | Listing stock on day one. |
| `margin_per_unit` | Revenue minus cost of goods, in ringgit. |

Per shop:

| Variable | Meaning |
|---|---|
| `noise_sigma` | Lognormal noise applied to daily demand. |
| `campaigns` | Campaign dates. Single-day events in stage 1. **Assumptions, not published facts.** |
| `campaign_lift` | Shop-level multiplier. A SKU's lift is `1 + (campaign_lift − 1) × campaign_sensitivity`. |

Events:

| Variable | Meaning |
|---|---|
| `exogenous_stockout` | A forced stockout window, so censored data exists regardless of agent quality. |
| `regime_change` | A permanent step change in `mean_when_demand` from a given day. |

### Observation — the only channel to the agent

Per day: `date`, the campaign calendar, and per SKU `listing_stock_start`, `units_sold`, `cancellations[{reason}]`, `listing_paused`. Listing history indicates whether checkout was available for the full selling day. Receipts and stock corrections report confirmed sellable units. Seller replies appear in `seller_replies[]`.

**Never in the stream:** `demand_probability`, `mean_when_demand`, `campaign_sensitivity`, `noise_sigma`, `campaign_lift`, true demand, true stock.

### Seller-provided — revealed only when asked

Lead time and `supplier_cap` per SKU. The scripted seller answers only what is asked and returns "I don't know" for anything unscripted, so no information leaks for free.

### Cost model

`holding_cost_per_unit_day`, `order_fixed_cost`. Lost margin equals `margin_per_unit`. Oversell is **not** a cost — it is a constraint, capped at NFR below 10%, with penalty points reported.

## The three demo SKUs

| | A — Steady | B — Intermittent | C — Campaign-sensitive |
|---|---|---|---|
| `demand_probability` | 1.0 | 0.3 | 1.0 |
| `mean_when_demand` | 6 | 4 | 2 |
| Expected daily demand | 6.0 | 1.2 | 2.0 |
| `campaign_sensitivity` | 0.3 | 0.0 | 1.0 |
| Campaign-day demand | ~26 | ~1.2 | ~24 |
| `lead_time_days` | 5 | 7 | 10 |
| `initial_stock` | 40 | 12 | 15 |
| `margin_per_unit` | RM 12 | RM 25 | RM 40 |
| `supplier_cap` | 120 | 60 | 40 |

Why these three:

- **A** is the sanity check. If the agent cannot estimate a steady series, nothing else matters.
- **B** is the hard estimation case. A 7-day average invents demand on zero days and over-orders.
- **C** is where the money is lost, and where reacting is too late. Its 10-day lead time against a 24-unit campaign spike means the decision must be made well before the campaign.

## Scenarios

| File | Campaigns | Events | What it stresses |
|---|---|---|---|
| `S1-clean-steady.json` | none | none | Estimator sanity on plain demand |
| `S3-campaign-transfer.json` | 9.9, 11.11, 12.12 | SKU-C forced out of stock 9–11 Nov | Learning this shop's campaign lift, then applying it to 12.12 |
| `S5-regime-break.json` | 9.9, 11.11, 12.12 | S3's stockout, plus SKU-A steps from 6 to 15 units/day on 29 Sep | Whether the agent notices its own record is stale and supersedes it |

S3 carries the headline. S5 carries the honesty case. S1 is the control.

## Deferred to stage 2

Weekly and monthly seasonality, trend, dispersion, lift drift and variance, pre-campaign ramp and post-campaign dip, supplier misses, stock damage, reporting lag, missing days, cancelled orders counted as sales, returns not restocked, seller budget cap, price and discount changes.

Each is real. None is needed to test whether the context mechanism changes a decision.
