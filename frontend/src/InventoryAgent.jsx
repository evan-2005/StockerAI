import React, {useEffect, useRef} from 'react';
import {TradingDayControl} from './SellerCentre';
import {sellerLink} from './sellerNavigation';
import {ForecastEvidence, forecastName, formatUnits, orderTitle, reviewIndex, shortDate} from './WeekActivity';
import './inventoryAgent.css';

const units = n => formatUnits(n) + (n === 1 ? ' unit' : ' units');

function orderAdjustment(day) {
  const reason = day.decisionReason ?? '';
  if (reason.startsWith('Limited by ')) {
    const minimum = ' below the minimum order';
    const bound = reason.slice('Limited by '.length).replace(minimum,'');
    const limit = bound[0].toUpperCase() + bound.slice(1);
    return reason.endsWith(minimum)
      ? `${limit} kept the order below the supplier’s ${day.limits.minimum}-unit minimum, so I skipped it.`
      : `${limit} limited my order to ${units(day.proposed)}.`;
  }
  if (reason === 'buy disclosed minimum') return `I raised the order to the supplier’s ${day.proposed}-unit minimum.`;
  if (reason === 'skip unprofitable minimum') return `Ordering the ${day.limits.minimum}-unit minimum would cost more than the extra sales would earn, so I skipped it.`;
  return '';
}

function DailyDecision({day,week}) {
  const buffer = week.safetyStockUnits ?? 0;
  const target = day.forecast?.target ?? day.selloutTarget ?? (Math.ceil(day.closingEstimate ?? 0) + buffer);
  const needed = day.requested ?? Math.max(0,target - day.closing);
  const evidence = week.agent.filter(entry => entry.date <= day.date && day.exactDates?.includes(entry.date));
  let basis = day.closingEstimate == null ? 'I had no in-stock sales estimate for tomorrow.'
    : `I expected to sell about ${units(day.closingEstimate)} tomorrow.`;
  if (day.forecast) {
    basis = `I used the ${forecastName(day.forecast)} to plan for ${units(day.forecast.units)} in sales tomorrow.`;
  } else if (day.selloutTarget != null) {
    const growth = week.selloutGrowthPercent;
    basis = growth ? `I planned for ${growth}% more sales than the last sellout, rounded up to ${units(target - buffer)}.`
      : `After the last sellout, I planned for ${units(target - buffer)} in sales tomorrow.`;
  }
  const difference = needed ? `With ${units(day.closing)} left at close, I needed ${units(needed)} more.`
    : `The ${units(day.closing)} left at close covered my ${target}-unit target.`;
  return <article className="work-panel agent-decision" aria-labelledby="daily-decision">
    <p className="review-date">Closing review · <time dateTime={day.date}>{shortDate(day.date)} {day.date.slice(0,4)}</time></p>
    <h2 id="daily-decision">{orderTitle(day)}</h2>
    <p className="agent-rationale">{basis} {buffer > 0 && `I added ${units(buffer)} for safety stock. `}{difference} {orderAdjustment(day)}
      {day.submitted == null && day.proposed > 0 && ` I proposed ${units(day.proposed)}. No order was submitted.`}
      {day.submitted != null && day.submitted !== day.ordered && ` I submitted ${units(day.submitted)} and the supplier accepted ${units(day.ordered)}.`}</p>
    <dl className="agent-quantities">
      <div><dt>Target for tomorrow</dt><dd>{units(target)}</dd></div>
      <div><dt>Left at close</dt><dd>{units(day.closing)}</dd></div>
      <div><dt>Needed before limits</dt><dd>{units(needed)}</dd></div>
    </dl>
    <h3>Sales evidence</h3>
    <p>{day.observationType === 'unknown' ? 'The shelf was empty all day, so demand was unknown.'
      : day.observationType === 'lower_bound' ? `All ${units(day.sold)} sold. Demand was at least that high.`
      : `${units(day.sold)} sold while the listing had stock throughout the day.`}
      {evidence.length > 0 && ` The in-stock average was ${formatUnits(day.closingEstimate)} units per day across ${evidence.length} ${evidence.length === 1 ? 'review' : 'reviews'}.`}</p>
    {(day.forecast || day.patternTrial) && <ForecastEvidence forecast={day.forecast ?? day.patternTrial} growthPercent={week.selloutGrowthPercent}/>}
    {evidence.length > 0 && <details><summary>View sales used for the in-stock average</summary>
      <ul className="agent-sales">{evidence.map(entry=><li key={entry.date}><time dateTime={entry.date}>{shortDate(entry.date)}</time><b>{units(entry.sold)} sold</b></li>)}</ul>
    </details>}
    <details><summary>Order details</summary>
      <dl className="agent-facts">
        {day.limits && <>
          <div><dt>Supplier minimum</dt><dd>{units(day.limits.minimum)}</dd></div>
          <div><dt>Cash available</dt><dd>RM{formatUnits(day.limits.cash)} · covers {units(day.limits.affordable)}</dd></div>
          <div><dt>Storage available</dt><dd>{units(day.limits.space)}</dd></div>
        </>}
        <div><dt>Proposed order</dt><dd>{units(day.proposed)}</dd></div>
        <div><dt>Submitted to supplier</dt><dd>{day.submitted == null ? 'No submission' : units(day.submitted)}</dd></div>
        <div><dt>Accepted by supplier</dt><dd>{day.submitted == null ? 'No submission' : units(day.ordered)}</dd></div>
      </dl>
    </details>
  </article>;
}

export default function InventoryAgent({shop,params,pattern,patterns}) {
  const {week} = pattern;
  const days = week.agent;
  const selected = params.get('review') || (!params.has('pattern') && params.get('date'));
  const index = reviewIndex(week,selected);
  const day = days[index];
  const active = useRef(null);
  useEffect(()=>{
    const button = active.current;
    const list = button.parentElement;
    if (button.offsetTop < list.scrollTop || button.offsetTop + button.offsetHeight > list.scrollTop + list.clientHeight) {
      list.scrollTop = button.offsetTop;
    }
  },[day.date,pattern.id]);
  function select(date,id = pattern.id) {
    location.replace(sellerLink('/inventory',shop,{pattern:id,review:date}));
  }
  return <main className="inventory-agent">
    <div className="work-title"><div><h1>Inventory agent</h1><p>Simulated closing reviews · SKU {week.terms?.sku ?? 'A'}</p></div>
      <TradingDayControl days={days} index={index} onSelect={select}/>
    </div>
    <label className="agent-pattern">Demand pattern <select value={pattern.id} onChange={e=>select(day.date,e.target.value)}>
      {patterns.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}
    </select></label>
    {selected && selected !== day.date && <p role="status">This simulation has daily reviews from {shortDate(days[0].date)} to {shortDate(days.at(-1).date)} {days[0].date.slice(0,4)}. Showing {shortDate(day.date)}.</p>}
    <div className="agent-layout">
      <DailyDecision day={day} week={week}/>
      <section className="work-panel agent-history" aria-labelledby="history-title">
        <h2 id="history-title">Decision history</h2>
        <div className="agent-history-list">{days.slice().reverse().map(entry=><button key={entry.date} type="button"
          ref={entry.date === day.date ? active : undefined} aria-current={entry.date === day.date ? 'date' : undefined}
          onClick={()=>select(entry.date)}><time dateTime={entry.date}>{shortDate(entry.date)}</time><strong>{orderTitle(entry)}</strong></button>)}</div>
      </section>
    </div>
  </main>;
}
