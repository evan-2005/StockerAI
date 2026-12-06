import steady from '../../scenarios/S1-clean-steady.json' with { type: 'json' };
import campaign from '../../scenarios/S3-campaign-transfer.json' with { type: 'json' };
import shift from '../../scenarios/S5-regime-break.json' with { type: 'json' };

const scenarios = new Map([steady,campaign,shift].map(config => [config.id,config]));
scenarios.set('test-6', steady);

function count(value, field) {
  if (!Number.isSafeInteger(value) || value < 0) {
    throw Error(field + ' must be a nonnegative whole number.');
  }
  return value;
}

function windowScore(dates, records, rules) {
  const row = {ending:dates.at(-1),orders:null,non_fulfilled:null,nfr:null,points:null};
  if (dates.length < rules.nfr_window_days) return {...row,status:'Awaiting full window'};
  const days = dates.map(date => records.get(date));
  if (days.some(d => d?.total_orders == null || d.non_fulfilled_orders == null)) {
    return {...row,status:'Incomplete'};
  }
  row.orders = days.reduce((n,d) => n+d.total_orders,0);
  row.non_fulfilled = days.reduce((n,d) => n+d.non_fulfilled_orders,0);
  if (!row.orders) return {...row,status:'N/A — no orders'};
  row.nfr = row.non_fulfilled/row.orders;
  row.points = 0;
  for (const tier of rules.penalty_points) {
    if (row.nfr >= tier.nfr_min && row.non_fulfilled >= tier.non_fulfilled_min &&
        (tier.non_fulfilled_max == null || row.non_fulfilled <= tier.non_fulfilled_max)) {
      row.points = Math.max(row.points,tier.points);
    }
  }
  return {...row,status:row.nfr >= rules.nfr_cap ? 'Breach' : 'Within limit'};
}

export function offlineScore(run) {
  const config = scenarios.get(run?.scenario_id);
  if (!config || !config.arms.includes(run.arm)) throw Error('Unrecognized scenario or evaluation arm.');
  count(run.seed,'seed');
  if (!Array.isArray(run.days)) throw Error('Expected a saved run with a days array.');
  const start = config.horizon.start;
  const end = run.scenario_id === 'test-6' ? '2026-06-08' : config.horizon.end;
  const calendar = [];
  for (let t = Date.parse(start); t <= Date.parse(end); t += 86400000) {
    calendar.push(new Date(t).toISOString().slice(0,10));
  }
  const allowedDates = new Set(calendar);
  const records = new Map();
  const margins = new Map(config.skus.map(s => [s.id,s.margin_per_unit]));
  let orderCost = 0, stockUnits = 0, lostMargin = 0, downtime = 0;
  for (const day of run.days) {
    if (!allowedDates.has(day?.date) || records.has(day.date)) {
      throw Error('Duplicate or out-of-horizon date: ' + day?.date);
    }
    for (const key of ['total_orders','non_fulfilled_orders']) {
      if (day[key] != null) count(day[key],key);
    }
    if (day.total_orders != null && day.non_fulfilled_orders > day.total_orders) {
      throw Error('Non-fulfilled orders exceed total orders on ' + day.date);
    }
    if (!day.lost_units_by_sku || typeof day.lost_units_by_sku !== 'object' || Array.isArray(day.lost_units_by_sku)) {
      throw Error('Expected lost_units_by_sku keyed by SKU on ' + day.date);
    }
    for (const [sku,units] of Object.entries(day.lost_units_by_sku)) {
      if (!margins.has(sku)) throw Error('Unknown SKU in lost units on ' + day.date);
      lostMargin += margins.get(sku)*count(units,'lost units');
    }
    orderCost += config.cost_model.order_fixed_cost*count(day.restock_orders,'restock_orders');
    stockUnits += count(day.closing_stock_units,'closing_stock_units');
    if (day.listing_downtime_minutes === null) downtime = null;
    else {
      const minutes = count(day.listing_downtime_minutes,'listing_downtime_minutes');
      if (downtime !== null) downtime += minutes;
    }
    records.set(day.date,day);
  }
  const missing = calendar.filter(date => {
    const day = records.get(date);
    return day?.total_orders == null || day.non_fulfilled_orders == null;
  });
  const rules = config.marketplace;
  const windows = calendar.map((_,i) =>
    windowScore(calendar.slice(Math.max(0,i+1-rules.nfr_window_days),i+1),records,rules));
  let peak = null;
  for (const row of windows) {
    if (row.points !== null && (!peak || row.points > peak.points)) {
      peak = {points:row.points,ending:row.ending};
    }
  }
  const holdingCents = stockUnits*Math.round(config.cost_model.holding_cost_per_unit_day*100);
  const partialCosts = records.size !== calendar.length;
  const knownBreach = windows.some(w => w.status === 'Breach');
  return {
    scenario_id:run.scenario_id,arm:run.arm,seed:run.seed,start,end,missing_dates:missing,
    status:missing.length ? 'Incomplete' : knownBreach ? 'Breach' : 'Eligible',
    known_breach:knownBreach,
    daily_orders:Object.fromEntries(run.days
      .filter(day => day.total_orders != null || day.non_fulfilled_orders != null)
      .map(day => [day.date,{total_orders:day.total_orders ?? null,non_fulfilled_orders:day.non_fulfilled_orders ?? null}])),
    partial_costs:partialCosts,order_cost:orderCost,holding_cost:holdingCents/100,
    lost_margin:lostMargin,total_cost:((orderCost+lostMargin)*100+holdingCents)/100,
    downtime_minutes:partialCosts ? null : downtime,peak,windows
  };
}
