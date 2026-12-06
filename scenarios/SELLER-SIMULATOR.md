# Stocker simulator scenarios

[Open the public simulator](https://stockerai-demo.lovableopossum5.chatgpt.site/#/inventory/replay). Select a seller and replay seed, choose a decision policy, then use Next day or drag the timeline. Finish run shows the final scoreboard. Reset rewinds the same run to its first completed trading day. Monetary values in the UI are rounded to whole ringgit.

## Daily CSV exports

In **Evaluations → Single-run score**, load a saved run or the example and choose **Export daily orders CSV**. In **Four-arm comparison**, choose the saved dataset, scenario, seed and export arm. The file contains one row per calendar day of the selected run, including raw shop-wide `total_orders` and `non_fulfilled_orders`. Each customer order counts once. The `order_count_status` column distinguishes recorded counts, partial records and unavailable dates. Missing counts are blank, and recorded zero counts are written as zero.

In the **Inventory simulator** and **Model sandbox**, **Export daily CSV** includes placed orders, seller cancellations, units sold and unmet demand for each completed day and arm. Each registered demand unit generates one ordinary, single-unit buyer arrival before an arm runs. A paused listing or insufficient stock blocks checkout. A fixture may supply a multi-unit basket or a stale listing that accepts an unfulfillable basket. A seller cancellation counts once for the whole placed order. Stockout losses can therefore coexist with zero cancellations. Unit-only historical traces keep blank order counts. Newly generated worlds include the buyer schedule in their world hash.

## Experiment

How much do the replenishment rules cost when they manage the same Malaysian shop under identical demand? Each synthetic seller represents one category and carries three finished goods. Every policy runs on the same daily demand for a given fixture and seed. Policy decisions change stock, sales and later observations. Seller identities and product names are illustrative.

The numeric fixtures were committed at `3a0b2796ea2cb429a67275cdb2f2dfc747c511f3`. They define 187 trading days from 1 June through 4 December 2026 and five repeatable seeds. The comparison uses the registered 5/7/10-day lead times. The earlier one-day delivery concept and working-capital financing are outside this inventory experiment.

The **Inventory** tab explains the Live comparison agent’s daily closing reviews. Select a trading day to see its sales evidence, stock target and supplier outcome. Opening a product from the dashboard takes you to its **Inventory simulator** replay, which opens with the Prediction Algorithm. The Demand and stock chart overlays its closing stock with the fixed reorder rule for the same product, seed and trading dates. Both runs use the saved seller limits. The fixed reorder rule reviews inventory after sales. The Prediction Algorithm reviews opening stock after receipts and estimates demand from earlier completed days.

## Three seller scenarios

| Seller and location | Scenario | SKU A | SKU B | SKU C |
|---|---|---|---|---|
| Rumah Rapi, Petaling Jaya | [S1 · Steady demand](S1-clean-steady.json) | Dish soap | Laundry mesh bag | Floor cleaner |
| Seri Studio, Kuala Lumpur | [S3 · Campaign transfer](S3-campaign-transfer.json) | Face cleanser | Lip tint | Sunscreen |
| Kabel Kita, Johor Bahru | [S5 · Demand shift](S5-regime-break.json) | USB-C cable | Phone stand | Power bank |

**Rumah Rapi.** Replay an ordinary household shop without campaigns. Watch the intermittent laundry mesh bag alongside steady dish soap. The fixed rule orders the same batch size for either product, whereas the other rules can choose different quantities. Compare stockout SKU-days together with cost to see the trade-off between holding and service.

**Seri Studio.** The assumed 9 September and 11 November campaigns amplify demand. Sunscreen is forcibly unavailable from 9 through 11 November, even if units are held. Scrub to 11 November and check the paused label, zero available units and zero observed sales. Demand during the closure is hidden from the policy. The scorer can charge lost margin. The 12 December campaign appears on the calendar beyond the end of this replay. The baseline run does not establish transfer to that future date.

**Kabel Kita.** The campaign and closure schedule matches Seri Studio. On 29 September the underlying USB-C cable mean moves permanently from 6 to 15 units on demand days. Scrub across the following weeks and compare orders, arrivals and stockouts. A policy sees the resulting sales history. It receives no change-point flag.

### Fixed inputs shared by the three sellers

| Input | SKU A | SKU B | SKU C |
|---|---:|---:|---:|
| Opening units | 40 | 12 | 15 |
| Probability of demand on a day | 1 | 0.3 | 1 |
| Starting mean units on a demand day | 6 | 4 | 2 |
| Campaign sensitivity | 0.3 | 0 | 1 |
| Lead time in days | 5 | 7 | 10 |
| Supplier cap per order | 120 | 60 | 40 |
| Lost margin per unfilled unit | RM12 | RM25 | RM40 |

The generator applies mean-adjusted lognormal noise with sigma 0.35, the SKU's campaign sensitivity and the scenario event schedule. S3 and S5 use a shop campaign lift of 12. The daily multiplier is one plus sensitivity times the excess shop lift. Integer demand is generated once per seed and shared by all policies.

## Daily decision and score

1. Receive orders due today. Unreceived units remain in transit.
2. Apply listing closures and fulfil demand up to the sellable quantity. Unfilled demand disappears. A forced closure preserves physically held stock.
3. Give the policy the date, SKU, observed inventory and sales history, transit quantity, lead time and campaign calendar. A sale that exhausts available stock is only a lower bound on demand.
4. Validate the proposed nonnegative integer quantity, apply the supplier cap, and schedule receipt after the SKU's lead time. Inventory position is end-of-day visible stock plus units already in transit.
5. Charge RM0.05 per physical unit held overnight, RM20 per accepted order and the SKU margin for each unfilled demand unit. A stockout SKU-day counts once per SKU when the listing is closed or end-of-day inventory is zero. Downtime is a daily proxy. Ordered units include outstanding orders at the end of the horizon.

| Traditional policy | Rule |
|---|---|
| Fixed reorder point | Request 25 units if inventory position is 10 or less. Otherwise request zero. |
| Moving average | Average the last seven observed daily sales, including zeros. Target that rate times lead time plus three days of cover. Order the positive shortfall, rounded up. |
| Exponential smoothing | Start at three units/day. Update the rate with 30% weight on each new observation and 70% on the previous estimate. Use the same cover target and add a safety buffer of 1.65 times the square root of rate times lead time. |

### Seed 1 reference results

Each cell gives total cost in RM / stockout SKU-days / units ordered on 4 December. These are synthetic regression examples, not merchant forecasts.

| Seller | Fixed reorder point | Moving average | Exponential smoothing |
|---|---:|---:|---:|
| Rumah Rapi | 11,100.30 / 152 / 1,175 | 7,969.20 / 34 / 1,722 | 5,820.60 / 6 / 1,824 |
| Seri Studio | 12,582.30 / 150 / 1,200 | 9,227.65 / 48 / 1,750 | 6,470.05 / 17 / 1,873 |
| Kabel Kita | 19,360.50 / 170 / 1,275 | 10,034.05 / 51 / 2,389 | 7,018.95 / 20 / 2,549 |

## Plugging in a future policy

Register the adapter in a module loaded before Stockroom evaluates its policy list. A factory creates isolated policy memory for each run. Its asynchronous decision method receives a copy of the seller observation and returns a requested order quantity for that SKU. Example registration:

```js
import { registerPolicy } from './simulation.js';

registerPolicy('learning-model', {
  label: 'Learning model',
  create() {
    const model = createModelSession(); // Supply your model adapter here.
    return { decide: observation => model.orderQuantity(observation) };
  }
});
```

Use a server-side adapter for credentialed inference. Keep credentials out of the frontend. Keep the private demand generator, seed and scoring data outside the model request. Start each comparison from clean memory and compare policies under the same seed. A learned model needs its own evaluation across held-out runs before claiming improvement through experience.

### Hosted model page

[Open the model simulator](https://stockerai-demo.lovableopossum5.chatgpt.site/#/model). This URL works before and after connection. To enable it, edit `frontend/public/model-config.json` and publish the updated frontend. The browser loads the file at runtime. Set either or both fields.

| Field | Value |
|---|---|
| `decisionEndpoint` | HTTPS POST endpoint for one SKU decision. A same-origin relative path also works when your host routes it to the backend. |
| `modelAppUrl` | HTTPS link to a separately hosted model UI. Opens from the model page. |

The comparison sends one JSON POST per SKU and trading day. An example request for the first SKU looks like this.

```json
{
  "runId": "2bc1becc-5960-4d7c-afa6-788867dd19de",
  "observation": {
    "date": "2026-06-01", "sku": "A", "stock": 36, "leadDays": 5,
    "inTransit": 0, "campaigns": [],
    "history": [{"date":"2026-06-01","available":40,"sold":4,"paused":false}],
    "orderLimits": {
      "minimum": 8, "cap": 120, "remaining": 35, "paused": false,
      "maxUnits": 30, "ordersEnabled": true, "holdPaused": true
    }
  }
}
```

Return HTTP 200 and JSON such as `{"orderQty":12}`. Use a nonnegative whole number for the proposed units. Stocker applies the saved sizing factor, SKU minimum, supplier cap and remaining daily allowance before receiving stock in a later turn. The model receives a fresh run ID per comparison. Keep per-SKU memory scoped to both `runId` and `observation.sku`.

The configured endpoint handles up to 561 sequential decisions per full run. Each decision has a 60-second timeout. Stopping the run cancels the in-flight request. Playback uses already computed days. Configure a separate decision service when you add the model. The FastAPI evaluation endpoints score saved outcomes and serve recorded comparisons.

For an external endpoint, allow the published site origin in CORS, including POST and the Content-Type header. Keep inference credentials on the server. Visitors can initiate runs from this public page, so configure the model service's usage limits before enabling it.
