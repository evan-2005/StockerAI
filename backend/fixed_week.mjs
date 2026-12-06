// Run the same fixed reorder policy used on the Inventory screen.
import {readFileSync} from 'node:fs';
import {simulate, policies} from '../frontend/src/simulation.js';
import {defaults, orderDecision} from '../frontend/src/settings.js';

const {schedule, initialStock, rates, terms} = JSON.parse(readFileSync(0, 'utf8'));
const sku = terms.sku;
const fixture = {
  id: 'busy-week', shop: {campaigns: []}, seller: {supplier_cap: {[sku]: Infinity}},
  skus: [{id: sku, initial_stock: initialStock, lead_time_days: 1, margin_per_unit: rates.unit_margin}],
  cost_model: rates,
};
const cents = rm => Math.round(Number(rm) * 100);
const unitCost = cents(terms.unit_cost);
const fee = cents(rates.order_fixed_cost);
let cash = cents(terms.opening_cash);
const settings = {...defaults, maxUnits: Infinity, dailyLimit: Infinity};
const fixed = policies.fixed.create();
const constrainedFixed = {create: () => ({decide(state) {
  const proposed = fixed.decide(state);
  const affordable = Math.max(0, Math.floor((cash - fee) / unitCost));
  const space = Math.floor(terms.capacity / terms.space_per_unit) - state.stock - state.inTransit;
  const limits = {...state.orderLimits, minimum:terms.minimum_order, cap:Math.min(affordable,space)};
  return {proposed, quantity:orderDecision(proposed, settings, limits).quantity};
}})};
const days = await simulate(fixture, schedule, constrainedFixed, ({rows: [row]}) => {
  if (row.order) cash -= row.order * unitCost + fee;
  cash += row.sold * (unitCost + cents(rates.unit_margin));
}, settings);
const frames = days.map(({date, rows: [row]}) => ({
  date, sold: row.sold, closing: row.closingStock, ordered: row.order,
}));
process.stdout.write(JSON.stringify(frames));
