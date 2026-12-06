import {defaults,orderDecision} from './settings.js';
import {usualPolicy} from './usualPolicy.js';

export const policies = {
  usual: usualPolicy,
  fixed: {
    label: 'Fixed reorder point',
    create: () => ({ decide(s) {
      const position = s.stock + s.inTransit;
      return position <= 10 ? 25 : 0;
    } })
  },
  average: {
    label: 'Moving average',
    create: () => ({ decide(s) {
      const recent = s.history.slice(-7);
      const rate = recent.length ? recent.reduce((sum, row) => sum + row.sold, 0) / recent.length : 3;
      return Math.max(0, Math.ceil(rate * (s.leadDays + 3) - s.stock - s.inTransit));
    } })
  },
  smooth: {
    label: 'Exponential smoothing',
    create: () => ({ decide(s) {
      let rate = 3;
      for (const row of s.history) rate = 0.3 * row.sold + 0.7 * rate;
      return Math.max(0, Math.ceil(rate * (s.leadDays + 3) + 1.65 * Math.sqrt(rate * s.leadDays) - s.stock - s.inTransit));
    } })
  }
};

export function registerPolicy(id, policy) {
  if (!/^[a-z][a-z0-9-]*$/.test(id) || Object.hasOwn(policies, id) ||
      typeof policy?.create !== 'function' || !policy.label) throw Error('Invalid or duplicate policy');
  policies[id] = policy;
}

function randomSource(seed) {
  let state = seed >>> 0;
  return () => {
    state = (Math.imul(1664525, state) + 1013904223) >>> 0;
    return (state + 0.5) / 4294967296;
  };
}

export function makeWorld(fixture, seed = 1) {
  const random = randomSource(seed);
  const days = [];
  for (let time = Date.parse(fixture.horizon.start); time <= Date.parse(fixture.horizon.end); time += 86400000) {
    const date = new Date(time).toISOString().slice(0, 10);
    const campaign = fixture.shop.campaigns.includes(date);
    const items = fixture.skus.map(sku => {
      const events = fixture.events.filter(e => e.sku === sku.id);
      const shift = events.find(e => e.type === 'regime_change' && date >= e.day);
      const mean = shift?.mean_when_demand ?? sku.mean_when_demand;
      const normal = Math.sqrt(-2 * Math.log(random())) * Math.cos(2 * Math.PI * random());
      const sigma = fixture.shop.noise_sigma;
      const lift = campaign ? 1 + (fixture.shop.campaign_lift - 1) * sku.campaign_sensitivity : 1;
      const demand = random() < sku.demand_probability ? Math.round(mean * lift * Math.exp(sigma * normal - sigma * sigma / 2)) : 0;
      const paused = events.some(e => e.type === 'exogenous_stockout' && date >= e.from && date <= e.to);
      // The registered scenarios use one single-unit buyer arrival per demand unit.
      // Store arrivals before any policy runs, so all arms share the same customers.
      return { demand, paused, buyers: Array.from({length: demand}, () => ({units: 1})) };
    });
    days.push({date, items});
  }
  return days;
}

function checkout(item, available, date, sku) {
  if (item.buyers === undefined) return {sold: Math.min(available, item.demand)};
  const orders = [];
  let sold = 0, requested = 0;
  for (const [i, buyer] of item.buyers.entries()) {
    if (!Number.isSafeInteger(buyer.units) || buyer.units <= 0) throw Error('Invalid basket quantity');
    requested += buyer.units;
    if (item.paused) continue;
    const fulfilled = buyer.units <= available - sold;
    if (!fulfilled && !buyer.staleListing) continue;
    orders.push({id: date + '/' + sku + '/' + (i + 1), units: buyer.units,
      status: fulfilled ? 'fulfilled' : 'seller_cancelled'});
    if (fulfilled) sold += buyer.units;
  }
  if (requested !== item.demand) throw Error('Buyer baskets do not match world demand');
  return {sold, orders};
}

export async function simulate(fixture, world, policy, onDay, settings=defaults) {
  const agent = policy.create();
  const states = fixture.skus.map(s => ({ stock: s.initial_stock, pending: [], history: [], replies: {} }));
  const days = [];
  const totals = {cost: 0, downtime: 0, ordered: 0, demand:0, sold:0, skuDays:0};
  for (const [day, {date, items}] of world.entries()) {
    const rows = [];
    let remaining=settings.dailyLimit;
    for (const [i, sku] of fixture.skus.entries()) {
      const state = states[i];
      const arrived = state.pending.filter(o => o.day === day).reduce((n,o) => n + o.qty, 0);
      state.pending = state.pending.filter(o => o.day > day);
      state.stock += arrived;
      const {demand, paused} = items[i];
      const available = paused ? 0 : state.stock;
      let decision;
      if (policy.timing === 'opening') {
        const inbound = {};
        for (const shipment of state.pending) {
          const offset = shipment.day - day;
          inbound[offset] = (inbound[offset] ?? 0) + shipment.qty;
        }
        decision = await agent.decide(structuredClone({date, sku:sku.id, stock:available, history:state.history,
          campaigns:fixture.shop.campaigns, inbound, replies:state.replies}));
        if (decision.question === 'lead_time') state.replies.lead_time = sku.lead_time_days;
        if (decision.question === 'supplier_cap') state.replies.supplier_cap = fixture.seller.supplier_cap[sku.id];
      }
      const {sold, orders} = checkout(items[i], available, date, sku.id);
      state.stock -= sold;
      state.history.push({date, available, sold, paused});
      const limits={minimum:settings.minimums?.[fixture.id]?.[sku.id] ?? 1,
        cap:fixture.seller.supplier_cap[sku.id],remaining,paused};
      const listingStock = paused ? 0 : state.stock;
      if (policy.timing !== 'opening') {
        const observation = {date, sku:sku.id, stock:listingStock, leadDays:sku.lead_time_days,
          inTransit:state.pending.reduce((n,o) => n + o.qty, 0), history:state.history, campaigns:fixture.shop.campaigns,
          orderLimits:{...limits,maxUnits:settings.maxUnits,ordersEnabled:settings.ordersEnabled,holdPaused:settings.holdPaused}};
        decision = await agent.decide(structuredClone(observation));
      }
      const requested = typeof decision === "object" && decision !== null ? decision.quantity : decision;
      if (!Number.isSafeInteger(requested) || requested < 0) throw Error('Policy must return a nonnegative integer');
      const {quantity:order,reason}=orderDecision(requested,settings,limits);
      remaining-=order;
      totals.demand+=demand;
      totals.sold+=sold;
      totals.skuDays++;
      if (order) state.pending.push({day: day + sku.lead_time_days, qty: order});
      const cost = (demand - sold) * sku.margin_per_unit + state.stock * fixture.cost_model.holding_cost_per_unit_day
        + (order ? fixture.cost_model.order_fixed_cost : 0);
      totals.cost += cost;
      totals.downtime += Number(paused || state.stock === 0);
      totals.ordered += order;
      rows.push({id:sku.id, demand, closingStock:state.stock, arrived, available, sold, remaining:listingStock, proposed:decision?.proposed ?? requested, requested, order, reason, paused,
        ...(orders === undefined ? {} : {orders}),
        ...(policy.timing === 'opening' ? {question:decision.question ?? null, policyReason:decision.policyReason} : {})});
    }
    const counts = rows.every(row => row.orders !== undefined) ? {
      total_orders: rows.reduce((n, row) => n + row.orders.length, 0),
      non_fulfilled_orders: rows.reduce((n, row) => n + row.orders.filter(o => o.status === 'seller_cancelled').length, 0)
    } : {};
    days.push({date, rows, ...totals, ...counts});
    onDay?.(days.at(-1), day);
  }
  return days;
}
