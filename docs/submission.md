# Stocker: hackathon submission

## One-line summary

AI restock agent that keeps small Shopee sellers in stock through 11.11 sales

## Work link

https://claude.ai/artifact/RJwsB6op3qkR5xhZAoSbYJ

## Project description

**Stocker** is a restock assistant for small Shopee sellers who buy and hold their own stock. It learns each shop's normal demand and campaign spikes (9.9, 11.11, 12.12) and tells the seller, every day and for each product, how many units to reorder and when to pause a listing.

### The problem

When a listing hits zero, buyers can't order and it drops in search. If stock is set too high, the seller oversells, cancels orders and gets penalised. Both mistakes hide in the seller's own data: **sales show as zero while the shelf is empty**, so "nobody wanted it" and "we were sold out" look the same. Campaign days make this worse, because one day can bring several times the normal orders.

### What Stocker does

For each product, on each day that needs a decision, the agent returns:

- **Order quantity**: units to reorder today (zero is allowed)
- **Pause listing**: take the listing off sale when stock will run out before the next delivery arrives
- **One question at most**: it asks the seller only when a missing fact would change the order, such as a supplier's minimum order or cap
- **Records**: dated notes it keeps about the shop (supplier minimums, past campaign lift) and cites in later decisions

A demand estimator treats sold-out days as lower bounds instead of real demand, and learns how much each campaign lifts sales. A stock policy turns that into an order size. An ILMU model reviews each proposal using the shop's history and its saved records.

### Results

We replayed the same seeded buyers through four decision arms: a fixed reorder rule, a perfect-hindsight oracle, an ILMU model without memory, and an ILMU model with saved records.

- **Campaign scenario, 5 matched seeds (ILMU GLM 5.3 Flash):** the model with records cost **RM141,042.70** against **RM166,627.95** without records, about **15% lower**. It won 4 seeds and tied 1.
- **Example seed where the fixed rule fails:** ordering zero units of one product on 2 December cost the fixed rule **RM31,950** (RM30,136 of it lost margin), while the hindsight oracle cost RM1,914.

Every result in the app comes from saved runs, so judges can replay them without an API key.

### Try it

1. Open the work link.
2. **Dashboard**: pick a seller (Rumah Rapi, Seri Studio or Kabel Kita) and see its stock levels.
3. **Inventory**: choose a product to replay six months of sales day by day. Switch the ordering rule (fixed reorder point, moving average, exponential smoothing or Stocker's prediction) and watch cost, stockouts and orders change.
4. **Live comparison**: watch the four arms trade the same 30 days side by side, then compare final costs.

No login is needed.

### How it's built

- **Frontend:** React and Vite, styled as a seller-centre dashboard
- **Backend:** Python and FastAPI, with a day-by-day simulator for stock, supplier deliveries, order caps and costs
- **Model:** ILMU GLM 5.3 through ILMU's OpenAI-compatible API, with JSON proposals checked before they are accepted
- **Tests:** 118 backend tests plus frontend unit tests

The public link runs on saved results. Live model calls need the backend and an `ILMU_API_KEY` (see the README).

### Links

- **Repo:** https://github.com/evan-2005/StockerAI
- **Live app:** https://claude.ai/artifact/RJwsB6op3qkR5xhZAoSbYJ
