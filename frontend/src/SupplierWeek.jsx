import React, {useEffect, useState} from 'react';
import DemandPatternPicker, {comparisonDays, demandPatterns, extendPattern, savePattern, selloutGrowthPercent, simulatePattern} from './DemandPatternPicker';
import {sellerLink} from './sellerNavigation';
import WeekChart, {InfoTip} from './WeekChart';
import RestockSettings from './RestockSettings';
import InventoryAgent from './InventoryAgent';
import {AgentActivity, learning, orderTitle, reviewIndex, shortDate} from './WeekActivity';
import './supplierWeek.css';

const PLAY_STEP_MS = 700; // ~21s for the 30-day replay
const money = value => 'RM' + Number(value).toLocaleString('en-MY', {minimumFractionDigits:2, maximumFractionDigits:2});
function PolicyPane({days, week, index, agent = false, logLink}) {
  const day = days[index];
  const name = agent ? 'Our agent' : 'Fixed reorder';
  const selloutRule = week.selloutGrowthPercent ? ` After a sellout, plans for at least ${week.selloutGrowthPercent}% above units sold.` : '';
  const detail = agent
    ? day.patternTrial !== undefined
      ? `Learns rules from observed sales and checks their next-day predictions against the usual estimate’s. A rule with lower tested error can set the estimate. Adds ${week.safetyStockUnits} buffer units.`
      : day.forecast !== undefined ? `Checks trends and cycles against its usual estimate. Adds ${week.safetyStockUnits} buffer units.`
      : `Averages in-stock sales from recent reviews and saved records.${selloutRule} Adds ${week.safetyStockUnits ?? 0} buffer units.`
    : 'Requests 25 units when stock on hand plus incoming stock falls to 10 or less.';
  return <section className={'week-pane' + (agent ? ' context-pane' : '')} aria-label={name}>
    <div className="week-pane-intro">
      <div className="week-pane-title">
        <h2>{name}</h2><InfoTip label={'About ' + name}>{detail}</InfoTip>
        <strong className="week-order" aria-live={agent ? 'polite' : undefined}>{orderTitle(day)}</strong>
      </div>
      {agent ? <p className="week-learning"><strong>Learned today</strong> {learning(day,days[index-1])}{' '}
        <a className="week-log-link" href={logLink}>View action log <span aria-hidden="true">→</span></a></p>
        : <p>{detail}</p>}
    </div>
    <WeekChart days={days} week={week} index={index} fixed={!agent}/>
  </section>;
}

function MemoryReplay({replay, nextDayVisible}) {
  const [withRecord, setWithRecord] = useState(true);
  const fork = replay[withRecord ? 'with_record' : 'without_record'];
  const day = shortDate(replay.date);
  return <section className="week-memory" aria-label="Replay the agent’s decision">
    <h3>Replay our agent’s {day} decision</h3>
    <fieldset><legend>Earlier demand record</legend>
      {[[true,'With saved record'],[false,'Withhold record']].map(([enabled, label]) =>
        <label key={label}><input type="radio" name="demand-record" checked={withRecord === enabled}
          onChange={() => setWithRecord(enabled)}/>{label}</label>)}</fieldset>
    <p aria-live="polite"><strong>{fork.ordered} units ordered</strong> on {day}.{' '}
      {nextDayVisible && <> This quantity serves <strong>{fork.nextDayServed} buyers</strong> the next morning.</>}</p>
  </section>;
}

function Scorecard({baseline, agent, complete}) {
  const buyers = agent.served - baseline.served;
  const profit = Number(agent.profit) - Number(baseline.profit);
  const rate = d => d.nfr == null ? d.windowStatus : `${(100 * d.nfr).toFixed(0)}% · ${d.failed} of ${d.orders} orders`;
  const measures = [
    ['Buyers served',d => d.served],
    ['Seller profit',d => money(d.profit)],
    ['Stock decision cost',d => money(d.cost)],
    ['7-day non-fulfilment',rate],
  ];
  return <section className="week-score" aria-label="Performance scorecard">
    <div className="week-score-heading"><h2>{complete ? 'Final scorecard' : 'Performance to date'}</h2>
      <p className="week-delta">{buyers ? <strong>Our agent served {Math.abs(buyers)} {buyers > 0 ? 'more' : 'fewer'} buyers</strong> : 'Both served the same number of buyers'}
        <span> · {money(Math.abs(profit))} {profit === 0 ? 'profit difference' : profit > 0 ? 'more profit for our agent' : 'less profit for our agent'}</span></p>
      <span>Through {shortDate(baseline.date)}</span></div>
    <table className="week-comparison-score"><thead><tr><th scope="col">Policy</th>
      {measures.map(([label]) => <th scope="col" key={label}>{label}</th>)}</tr></thead>
      <tbody>{[['Fixed reorder',baseline],['Our agent',agent]].map(([policy,day]) =>
        <tr key={policy}><th scope="row">{policy}</th>{measures.map(([label,format]) => <td key={label}>{format(day)}</td>)}</tr>)}</tbody></table>
    <details><summary>Stock decision cost breakdown</summary>
      <table><thead><tr><th scope="col">Cost</th><th scope="col">Fixed reorder</th><th scope="col">Our agent</th></tr></thead>
        <tbody>{[['Lost margin','lost'],['Holding cost','holding'],['Restock fees','fees']].map(([label,key]) =>
          <tr key={key}><th scope="row">{label}</th><td>{money(baseline[key])}</td><td>{money(agent[key])}</td></tr>)}</tbody></table>
      <p>Buyers who reach an empty shelf cannot place an order. The simulator counts their lost margin. Non-fulfilment counts cancellations of placed orders.</p>
    </details>
  </section>;
}

export default function SupplierWeek({shop,params,page}) {
  const patterns = demandPatterns();
  const id = params.get('pattern') || 'steady';
  const saved = patterns.find(p => p.id === id);
  const [updated,setUpdated] = useState(null);
  const pattern = updated?.id === id ? updated : saved;
  const legacy = pattern && (pattern.week.judgeDemand.length !== comparisonDays || pattern.week.selloutGrowthPercent !== selloutGrowthPercent
    || !pattern.week.terms || pattern.week.agent[0]?.patternTrial === undefined);
  useEffect(() => {
    if (!legacy) return;
    const request = new AbortController();
    simulatePattern(extendPattern(saved.week.judgeDemand), request.signal, saved.week.terms).then(week => {
      if (request.signal.aborted) return;
      const rebuilt = {...saved,week};
      setUpdated(rebuilt);
      savePattern(rebuilt);
    }).catch(() => {
      // The original saved replay remains available offline.
    });
    return () => request.abort();
  }, [id,legacy]);
  if (!pattern) return <main><h1>Demand pattern unavailable</h1><p>Custom patterns are saved in the browser that created them.</p>
    {page === '/inventory' ? <a href={sellerLink('/inventory',shop)}>Open inventory agent</a> : <a href={sellerLink('/model',shop)}>Open Live comparison</a>}</main>;
  if (page === '/inventory') return <InventoryAgent shop={shop} params={params} pattern={pattern} patterns={patterns}/>;
  if (page === '/model/activity') return <AgentActivity shop={shop} params={params} pattern={pattern}/>;
  return <ComparisonWeek key={id} shop={shop} params={params} pattern={pattern} patterns={patterns} onConfigure={setUpdated}/>;
}

function ComparisonWeek({shop,params,pattern,patterns,onConfigure}) {
  const week = pattern.week;
  const lastDay = week.agent.length - 1;
  const index = reviewIndex(week,params.get('review'));
  const turningPoint = week.agent.findIndex(day => day.date === week.memoryReplay?.date);
  const [playing,setPlaying] = useState(false);
  const [mobileArm,setMobileArm] = useState('agent');
  const agent = week.agent[index];
  const complete = index === lastDay;
  function selectDay(i, id = pattern.id) {
    location.replace(sellerLink('/model',shop,{pattern:id,review:week.agent[i].date}));
  }
  useEffect(() => {
    if (!playing || complete) return;
    const timer = setTimeout(() => {
      const next = index + 1;
      selectDay(next);
      if (next === lastDay) setPlaying(false);
    }, PLAY_STEP_MS);
    return () => clearTimeout(timer);
  }, [playing,index,pattern.id,shop]);
  function play() {
    if (complete) selectDay(0);
    setPlaying(!playing);
  }
  return <main className="supplier-week comparison-week">
    <div className="week-page-title"><h1>Live comparison</h1><span>Simulated · SKU {week.terms?.sku ?? 'A'} · Dec 2026</span>
      <div className="week-options"><DemandPatternPicker pattern={pattern} patterns={patterns} onPause={() => setPlaying(false)}
        onSelect={id => {setPlaying(false); selectDay(index,id);}}/>
        <RestockSettings pattern={pattern} onApply={onConfigure} onPause={() => setPlaying(false)}/>
      </div>
      <a href={sellerLink('/model/sandbox',shop)}>Model sandbox</a></div>
    <div className="week-comparison-layout">
      <section className="week-clock" aria-label="Replay controls">
        <div className="week-timeline">
          <label htmlFor="comparison-timeline"><strong>{shortDate(agent.date)}</strong><small>Day {index + 1} of {week.agent.length}</small></label>
          <input id="comparison-timeline" type="range" aria-label="Replay day" aria-orientation="vertical" aria-valuetext={shortDate(agent.date)}
            min="0" max={lastDay} step="1" value={index}
            onChange={e => {setPlaying(false); selectDay(Number(e.target.value));}}/>
          <button className="primary" onClick={play}>{playing ? 'Pause' : complete ? 'Replay' : 'Play'}</button>
        </div>
      </section>
      <div className="week-comparison-body">
        <div className="week-mobile-policy" role="group" aria-label="Policy charts">
          <button aria-pressed={mobileArm === 'fixed'} onClick={() => setMobileArm('fixed')}>Fixed reorder <strong>{orderTitle(week.fixed[index])}</strong></button>
          <button aria-pressed={mobileArm === 'agent'} onClick={() => setMobileArm('agent')}>Our agent <strong>{orderTitle(agent)}</strong></button>
        </div>
        <div className="week-panes" data-mobile-arm={mobileArm}><PolicyPane days={week.fixed} week={week} index={index}/>
          <PolicyPane days={week.agent} week={week} index={index} agent
            logLink={sellerLink('/model/activity',shop,{pattern:pattern.id,review:agent.date,through:agent.date})}/></div>
        <Scorecard baseline={week.fixed[index]} agent={agent} complete={complete}/>
      </div>
    </div>
    {turningPoint >= 0 && index >= turningPoint && <MemoryReplay replay={week.memoryReplay} nextDayVisible={index > turningPoint}/>}
  </main>;
}
