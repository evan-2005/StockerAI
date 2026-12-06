import React from 'react';
import {dailyOrderCsv,replayOrderRows,savedOrderRows} from './dailyOrders.js';
import {sellerLink} from './sellerNavigation';

function download(rows,scenario,seed,source,filename) {
  const csv = dailyOrderCsv(rows,{scenario,seed,source});
  const url = URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url),1000);
}

export function SavedOrderExport({score,source}) {
  return <button type="button" disabled={!score?.daily_orders}
    onClick={()=>download(savedOrderRows(score),score.scenario_id,score.seed,source,
      [score.scenario_id,score.seed,score.arm,'daily-orders.csv'].join('-'))}>Export daily orders CSV</button>;
}

export function ReplayOrderExport({scenario,seed,runs,shop}) {
  return <div className="order-export"><button type="button" disabled={!Object.values(runs).some(days=>days?.length)}
    onClick={()=>download(replayOrderRows(runs),scenario,seed,'simulator',
      [scenario,seed,...Object.keys(runs),'daily-orders.csv'].join('-'))}>Export daily CSV</button>
    <small>Daily customer orders, seller cancellations, units sold and unmet demand. <a href={sellerLink('/evaluation',shop)}>View order scoring</a>.</small></div>;
}
