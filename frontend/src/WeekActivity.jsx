import React from 'react';
import {sellerLink} from './sellerNavigation';

const dateFormat = new Intl.DateTimeFormat('en-GB',{day:'numeric',month:'short',timeZone:'UTC'});
export const shortDate = date => dateFormat.format(new Date(date + 'T00:00:00Z'));
export const orderTitle = day => day.ordered ? `Ordered ${day.ordered} units` : 'No restock';

export function reviewIndex(week,date) {
  return Math.max(0,week.agent.findIndex(day => day.date === date));
}

function observation(day) {
  if (day.observationType === 'unknown') return 'Shelf empty all day. Demand unknown.';
  if (day.observationType === 'lower_bound') return `Sold out at ${day.sold}. Demand was at least ${day.sold} units.`;
  return `${day.sold} sold with stock remaining.`;
}

export const forecastName = f => f.method === 'cycle' ? `${f.period}-day cycle` : f.method === 'trend' ? 'sales trend' : 'sales sequence';

export function ForecastEvidence({forecast, growthPercent}) {
  const sales = forecast.evidence.map(row =>
    `${shortDate(row.day)} (${row.demand_type === 'lower_bound' ? 'sold out at ' + row.units_sold : row.units_sold + ' sold with stock left'})`);
  return <>
    {forecast.claim && <p><strong>{forecast.adopted ? 'Using this rule' : 'Testing this rule'}</strong> · {forecast.claim}
      {' '}Proposed on {shortDate(forecast.proposedOn)} from sales observed on {forecast.origins.map(shortDate).join(', ')}.</p>}
    <p>The {forecastName(forecast)} uses sales on {sales.join(', ')}.
    {forecast.method === 'cycle' && forecast.evidence.at(-1).demand_type === 'lower_bound' &&
      ` It allows ${growthPercent}% above each sellout and takes the highest estimate from those dates, giving ${forecast.units} units.`}
    </p>
    {forecast.comparisons ? <>
      <p>{forecast.checks ? `Across ${forecast.checks} later ${forecast.checks === 1 ? 'prediction' : 'predictions'}, the rule’s total error was ${forecast.patternError} units and the usual estimate’s error was ${forecast.usualError}.`
        : 'The first prediction is waiting for a sales outcome.'}
        {!forecast.adopted && ' the usual estimate sets the target until the rule has lower total error over at least three scored days, including two with stock left.'}</p>
      {forecast.checks > 0 && <details><summary>Compare the predictions</summary>
        <table><thead><tr><th scope="col">Date</th><th scope="col">Rule</th><th scope="col">the usual estimate</th><th scope="col">Sales</th></tr></thead>
          <tbody>{forecast.comparisons.map(c => <tr key={c.day}><th scope="row">{shortDate(c.day)}</th>
            <td>{c.pattern}</td><td>{c.usual}</td><td>{c.exact ? c.sold : 'At least ' + c.sold}</td></tr>)}</tbody></table>
        <p>Figures are units. A sellout counts against an estimate only when sales exceed it. Days with unknown demand are skipped.</p>
      </details>}
    </> : <p>Across {forecast.checks} recent predictions, this reduced total error by {formatUnits(forecast.gain)} units compared with the usual estimate.</p>}
  </>;
}

export function learning(day, previous) {
  if (day.forecast) {
    const f = day.forecast;
    const name = forecastName(f);
    const changed = !previous?.forecast || name !== forecastName(previous.forecast) || f.claim !== previous.forecast.claim;
    const start = changed && f.claim ? `Switched to the ${name} after ${f.checks} predictions. Its total error was ${f.patternError} units against the usual estimate’s ${f.usualError}.`
      : changed ? `Switched to the ${name}.` : observation(day);
    const estimate = changed ? 'It' : `The ${name}`;
    const limit = day.decisionReason?.startsWith('Limited') ? ' ' + day.decisionReason + '.' : '';
    return `${start} ${estimate} suggests ${f.units} sales tomorrow. Targeted ${f.target} units.${limit}`;
  }
  if (day.patternTrial) {
    const t = day.patternTrial;
    return `Testing the ${forecastName(t)} against the usual estimate. The rule predicts ${t.units} sales tomorrow. Using the usual estimate’s estimate of ${t.usualUnits}.`;
  }
  const fallback = previous?.forecast ? 'Returned to the usual estimate for this close. ' : '';
  return fallback + ordinaryLearning(day);
}

function ordinaryLearning(day) {
  if (day.selloutTarget != null) {
    const limit = day.decisionReason?.startsWith('Limited') ? ' ' + day.decisionReason + '.' : '';
    const sale = day.sold ? `Sold all ${day.sold} units.` : 'Shelf empty. Used the last sellout.';
    return `${sale} Targeted ${day.selloutTarget} for tomorrow.${limit}`;
  }
  const estimate = formatUnits(day.closingEstimate);
  const observed = observation(day);
  if (day.reassessment === 'flag') return `${observed} Flagged the earlier demand range for review.`;
  if (day.reassessment === 'reassess') return `${observed} Reassessed the demand estimate at ${estimate} units/day.`;
  if (day.record?.written === day.date) return `Saved ${day.exactDates.length} in-stock days as evidence for ${estimate} units/day.`;
  if (day.closingEstimate == null) return observed;
  const older = day.exactDates.filter(date => !day.recentDates.includes(date)).length;
  if (older) return `${observed} Estimated ${estimate} units/day using ${older} earlier ${older === 1 ? 'day' : 'days'} from memory.`;
  return `${observed} Estimated ${estimate} units/day from ${day.exactDates.length} in-stock ${day.exactDates.length === 1 ? 'day' : 'days'}.`;
}

export const formatUnits = value => new Intl.NumberFormat('en-MY',{maximumFractionDigits:2}).format(value);

export function AgentActivity({shop,params,pattern}) {
  const week = pattern.week;
  const through = reviewIndex(week,params.get('through') ?? params.get('review'));
  const index = Math.min(reviewIndex(week,params.get('review')), through);
  const day = week.agent[index];
  const cutoff = week.agent[through].date;
  const sku = week.terms?.sku ?? 'A';
  const back = sellerLink('/model',shop,{pattern:pattern.id,review:cutoff});
  return <main className="supplier-week week-activity">
    <div className="page-title"><div><h1>Agent activity</h1><p>{pattern.name} · SKU {sku} · Through {shortDate(cutoff)} 2026</p></div>
      <a href={back}>← Back to Live comparison</a></div>
    <div className="activity-layout">
      <nav className="week-review-list" aria-label="Daily action log"><h2>Action log</h2>
        {week.agent.slice(0,through+1).map(entry => {
          const href = sellerLink('/model/activity',shop,{pattern:pattern.id,through:cutoff,review:entry.date});
          return <a key={entry.date} href={href} aria-current={entry.date === day.date ? 'date' : undefined}
            onClick={event => {if (!event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) {event.preventDefault(); location.replace(href);}}}>
            <time dateTime={entry.date}>{shortDate(entry.date)}</time><strong>{orderTitle(entry)}</strong></a>;
        })}
      </nav>
      <article className="week-review-detail" aria-label="Selected closing review">
        <span className="week-date">{shortDate(day.date)} 2026 · SKU {sku}</span>
        <h2>{orderTitle(day)}</h2>
        <section><h3>Learned today</h3><p>{learning(day,week.agent[index-1])}</p></section>
        <section><h3>Evidence at close</h3><p>{observation(day)}</p><p>{day.received} units received · {day.sold} sold · {day.closing} left at close</p>
          <p>Recent reviews: {day.recentDates.map(shortDate).join(', ')}.</p>
          {(day.forecast || day.patternTrial) && <ForecastEvidence forecast={day.forecast ?? day.patternTrial} growthPercent={week.selloutGrowthPercent}/>}
          {day.record && <p>Demand record saved {shortDate(day.record.written)}. {day.record.sales.map(row => `${shortDate(row.date)} · ${row.sold} sold`).join(' / ')}.</p>}
        </section>
        <section><h3>Restock decision</h3><dl className="week-log-values">
          <div><dt>In-stock sales average</dt><dd>{day.closingEstimate == null ? 'Unavailable' : formatUnits(day.closingEstimate) + ' units/day'}</dd></div>
          <div><dt>Safety stock</dt><dd>{week.safetyStockUnits ?? 0} units</dd></div>
          {day.forecast && <div><dt>Estimated sales tomorrow</dt><dd>{day.forecast.units} units · usual estimate {day.forecast.usualUnits}</dd></div>}
          {(day.forecast || day.selloutTarget != null) && <div><dt>Next-day stock target</dt><dd>{day.forecast?.target ?? day.selloutTarget} units</dd></div>}
          {day.limits && <>
            <div><dt>Restock needed before limits</dt><dd>{day.requested} units</dd></div>
            <div><dt>Minimum order</dt><dd>{day.limits.minimum} units</dd></div>
            <div><dt>Cash available</dt><dd>RM{formatUnits(Number(day.limits.cash))} · {day.limits.affordable} units affordable</dd></div>
            <div><dt>Purchase cost</dt><dd>RM{formatUnits(Number(day.limits.unit_cost))}/unit</dd></div>
            <div><dt>Space available</dt><dd>{week.terms.capacity - day.closing * week.terms.space_per_unit} slots · room for {day.limits.space} units</dd></div>
            <div><dt>Decision basis</dt><dd>{day.decisionReason}</dd></div>
          </>}
          <div><dt>Proposed</dt><dd>{day.proposed} units</dd></div>
          <div><dt>Submitted</dt><dd>{day.submitted == null ? 'No order' : day.submitted + ' units'}</dd></div>
          <div><dt>Supplier outcome</dt><dd>{day.submitted == null ? 'No submission' : day.ordered + ' units accepted'}</dd></div>
        </dl></section>
      </article>
    </div>
  </main>;
}
