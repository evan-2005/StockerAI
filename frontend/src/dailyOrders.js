export function savedOrderRows(score) {
  const rows = [];
  const end = Date.parse(score.end);
  for (let t = Date.parse(score.start); t <= end; t += 86400000) {
    const date = new Date(t).toISOString().slice(0,10);
    const counts = score.daily_orders[date];
    rows.push({date,arm:score.arm,total_orders:counts?.total_orders,
      non_fulfilled_orders:counts?.non_fulfilled_orders});
  }
  return rows;
}

export function replayOrderRows(runs) {
  return Object.entries(runs).flatMap(([arm,days]) => days.map((day,index) => {
    const prior = days[index-1];
    const demand = day.demand - (prior?.demand ?? 0);
    const sold = day.sold - (prior?.sold ?? 0);
    return {date:day.date,arm,total_orders:day.total_orders,non_fulfilled_orders:day.non_fulfilled_orders,
      units_sold:sold,unfilled_units:demand-sold};
  }));
}

const columns = ['date','scenario_id','seed','arm','source','total_orders','non_fulfilled_orders',
  'order_count_status','units_sold','unfilled_units'];

export function dailyOrderCsv(rows,{scenario,seed,source}) {
  const lines = [columns.join(',')];
  for (const row of rows) {
    const recorded = [row.total_orders,row.non_fulfilled_orders].filter(n => n != null).length;
    const data = {...row,scenario_id:scenario,seed,source,
      order_count_status:['unavailable','partial','recorded'][recorded]};
    lines.push(columns.map(column => data[column] ?? '').join(','));
  }
  return lines.join('\r\n')+'\r\n';
}
