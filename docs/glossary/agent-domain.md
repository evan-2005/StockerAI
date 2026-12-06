# Agent Domain

The vocabulary the agent reasons in and writes into its **Record**s. One word per concept, so that claims, rationales and evidence stay comparable over time.

## Demand

**Demand**:
The units buyers would order for a SKU on a day if the listing were available.
_Avoid_: Sales, orders, volume

**Observed sales**:
The units the **Observation stream** reports as sold. They understate **Demand** whenever the listing was unavailable.
_Avoid_: Sales, actual sales, recorded sales

**Censored demand**:
**Observed sales** from a period when the listing was unavailable, where the **Demand** is unknown rather than zero.
_Avoid_: Missing data, truncated demand, hidden demand

**Demand estimate**:
A point value for **Demand** over a stated window, accompanied by an **Observed range** when enough eligible observations exist.
_Avoid_: Forecast, prediction, projection

**Observed range**:
The lowest and highest daily **Observed sales** among the eligible observations for a SKU.
_Avoid_: Confidence interval, prediction interval

**Campaign**:
A marketplace-wide promotional event that lifts **Demand** on and around its date. Dates are assumptions, not published facts.
_Avoid_: Sale, promo, mega sale

**Campaign lift**:
The ratio of **Demand** during a **Campaign** to the baseline **Demand** for the same SKU.
_Avoid_: Spike, multiplier, surge

## Stock

**Listing stock**:
The quantity a marketplace shows as available for a SKU. The only stock number an agent may change.
_Avoid_: Inventory, stock, quantity

**Stockout**:
A period when **Listing stock** is zero and the listing cannot be ordered.
_Avoid_: Out of stock, OOS, zero stock

**Listing downtime**:
The total time a SKU spends in **Stockout**. It costs sales but carries no marketplace penalty.
_Avoid_: Zero-stock hours, unavailability, shutter time

**Days of cover**:
**Listing stock** divided by the average daily **Demand estimate**.
_Avoid_: Days of supply, runway, stock days

**Oversell**:
An accepted order the seller cannot fulfil, forcing a seller-initiated cancellation.
_Avoid_: Overcommit, undersupply, stock-out cancellation

**Pause**:
Removing a listing from sale to prevent **Oversell**, at the cost of **Listing downtime**.
_Avoid_: Delist, deactivate, hide

## Supply

**Lead time**:
The number of days from the seller placing a **Restock** with the supplier until the seller receives the units and can sell them.
_Avoid_: Delivery time, turnaround, shipping time

**Supplier cap**:
The maximum number of units of one SKU that the seller can order from the supplier in a single **Restock**.
_Avoid_: Order limit, capacity

**Minimum order quantity (MOQ)**:
The smallest quantity a supplier accepts when the seller places a **Restock**. For a per-SKU minimum of 12 units, a seller can skip the restock or order at least 12 units.

**Minimum order quantity (MOQ)**:
The smallest quantity a supplier accepts when the seller places a **Restock**. For a per-SKU minimum of 12 units, a seller can skip the restock or order at least 12 units.

**Restock**:
An order that adds units, arriving after the **Lead time**.
_Avoid_: Purchase order, reorder, replenishment

**Safety stock**:
Units held above expected **Demand** over the **Lead time**, to absorb variance.
_Avoid_: Buffer, reserve, cushion

## Marketplace rules

**Ship By deadline**:
The latest time the seller must hand an accepted order to the courier for shipment to count as on time. The buyer may receive the parcel later.
_Avoid_: Delivery deadline

**Automatic cancellation**:
The marketplace closing an order because a required fulfilment step was missed by its cutoff. An order can remain open after its **Ship By deadline**.
_Avoid_: Late shipment

**Non-fulfilment rate**:
The share of orders in the last seven days cancelled by the seller, cancelled by the system, or returned or refunded for seller fault. Written NFR in Shopee's own documentation.
_Avoid_: Cancellation rate, defect rate, failure rate

**Penalty points**:
The marketplace's sanction score for fulfilment violations. Its thresholds trigger campaign exclusion and account freeze.
_Avoid_: Demerit, strike, violation score

**Autonomy level**:
The seller-set permission tier governing whether the agent advises, requests approval, or writes within caps.
_Avoid_: Permission, mode, trust level

## Context records

**Record**:
A typed, agent-written statement about the shop or a SKU, carrying its evidence, confidence and validity dates.
_Avoid_: Note, memory, fact, lesson

**Claim**:
The single assertion a **Record** makes.
_Avoid_: Content, statement, body

**Decision impact**:
The way a **Record** changes a decision, stated inside the **Record** itself.
_Avoid_: Implication, takeaway, action

**Falsifier**:
The observation that would prove a **Record**'s **Claim** wrong.
_Avoid_: Test, condition, check

**Confidence**:
A **Record**'s stated strength, decaying as time passes without verification.
_Avoid_: Certainty, weight, probability

**Supersede**:
To replace a **Record** with a newer one while keeping the old version for audit.
_Avoid_: Update, overwrite, delete
