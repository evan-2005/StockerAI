const dayLength = 86400000;

function priorSales(history, date, campaigns) {
  const start = new Date(Date.parse(date) - 14 * dayLength).toISOString().slice(0,10);
  let total = 0, count = 0;
  for (const row of history) {
    if (row.date >= start && row.date < date && !campaigns.includes(row.date) &&
        !row.paused && row.available > row.sold) {
      total += row.sold;
      count++;
    }
  }
  return {total, count};
}

function campaignLift(history, campaigns) {
  for (let i = history.length - 1; i >= 0; i--) {
    const row = history[i];
    if (row.paused || row.available <= row.sold || !campaigns.includes(row.date)) continue;
    const baseline = priorSales(history, row.date, campaigns);
    if (baseline.total > 0) return {numerator:row.sold * baseline.count, denominator:baseline.total};
  }
  return {numerator:1, denominator:1};
}

// Opening review used by the registered deterministic arm (policy/__init__.py).
function decide({date, stock, history, campaigns, inbound, replies}) {
  if (replies.lead_time == null) return {quantity:0, question:'lead_time', policyReason:'unknown lead time'};
  if (replies.supplier_cap == null) return {quantity:0, question:'supplier_cap', policyReason:'awaiting supplier cap'};
  const demand = priorSales(history, date, campaigns);
  if (!demand.count) return {quantity:0, policyReason:'insufficient demand evidence'};

  // Use a common denominator until the final ceiling, as in Python's Fraction projection.
  const lift = campaignLift(history, campaigns);
  const scale = demand.count * lift.denominator;
  let projected = stock * scale, shortage = 0;
  const today = Date.parse(date);
  for (let offset = 0; offset < 2 * replies.lead_time; offset++) {
    const dateKey = new Date(today + offset * dayLength).toISOString().slice(0,10);
    projected += (inbound[offset] ?? 0) * scale;
    projected -= demand.total * (campaigns.includes(dateKey) ? lift.numerator : lift.denominator);
    if (offset < replies.lead_time) projected = Math.max(0, projected);
    else shortage = Math.max(shortage, -projected);
  }
  return {quantity:Math.min(replies.supplier_cap, Math.ceil(shortage / scale)), policyReason:'lead-time coverage'};
}

export const usualPolicy = {
  label:'Prediction Algorithm',
  timing:'opening',
  create:() => ({decide})
};
