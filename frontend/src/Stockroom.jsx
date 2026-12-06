import React, {useEffect, useRef, useState} from 'react';
import {sellers} from './sellers';
import {sellerLink} from './sellerNavigation';
import {makeWorld, policies, simulate} from './simulation';
const cash = n => 'RM ' + Math.round(n).toLocaleString('en-MY');
const dateLabel = date => new Date(date + 'T00:00:00Z').toLocaleDateString('en-GB',{day:'numeric',month:'short',timeZone:'UTC'});
import {CostChart,DemandChart} from './Charts';
import {ReplayOrderExport} from './OrderExport';
import './replay.css';
import DemandStockChart from './DemandStockChart';
import QuickGuide from './QuickGuide';
const explanations = {
  usual: 'At the start of each day, the algorithm checks recent sales, upcoming campaigns and deliveries already on the way. Once it knows the delivery time and supplier cap, it asks for enough stock to cover the projected shortage.',
  fixed: 'Add remaining listing stock to units already on order. At 10 units or fewer, request 25. Above 10, order zero. For example, 4 remaining + 6 incoming triggers an order; 4 + 7 does not.',
  average: 'Average up to seven days of observed sales, including zero-sales days. Target enough units for the delivery lead time plus three days, then order the gap after counting remaining and incoming units.',
  smooth: 'Weight the latest observed sales at 30% and the previous estimate at 70%, starting at three units per day. Order enough to cover the lead time plus three days and a safety buffer, after counting remaining and incoming units.'
};
const policyEntries = Object.entries(policies);
const comparisonPolicies = {usual:'fixed', fixed:'usual'};

function ReplayShortcuts({fixture, series, step, seek}) {
  const dates = fixture.shop.campaigns.map(date => ({date, label: 'Campaign'}));
  if (fixture.id === 'S3-campaign-transfer') {
    dates.push({date: '2026-12-02', label: 'SKU C review'});
  }
  const shortcuts = dates.map(event => ({
    ...event, index: series.findIndex(day => day.date === event.date)
  })).filter(event => event.index >= 0).sort((a,b) => a.index - b.index);
  if (!shortcuts.length) return null;
  return <div className="replay-shortcuts" role="group" aria-label="Jump to a replay event">
    <span>Jump to</span>
    {shortcuts.map(({date, label, index}) =>
      <button key={date + label} aria-current={index === step ? 'date' : undefined}
        onClick={() => seek(index)}>{dateLabel(date)} · {label}</button>)}
  </div>;
}

function TradingActivity({series,step,seller}) {
  const day=series[step];
  const products=day.rows.map((row,i)=>({...row,name:seller.items[i]})).sort((a,b)=>b.sold-a.sold);
  const highest=Math.max(1,products[0].sold);
  const events=[];
  for (let i=step; i>=0 && events.length<4; i--) {
    for (const [j,row] of series[i].rows.entries()) {
      for (const [type,units] of [['Restock ordered',row.order],['Delivery received',row.arrived]]) {
        if (units && events.length<4) events.push({type,units,sku:row.id,product:seller.items[j],date:series[i].date});
      }
    }
  }
  return <div className="activity-grid">
    <section className="panel"><div className="heading"><h2>Supplier activity</h2><small>Through {dateLabel(day.date)}</small></div>
      {events.length ? <ol className="supplier-events">{events.map(event=><li key={[event.date,event.sku,event.type].join('-')}>
        <div><strong>{event.product}</strong><small>{event.type} · {dateLabel(event.date)}</small></div><b>{event.units} units</b>
      </li>)}</ol> : <p className="no-events">No restocks or deliveries through {dateLabel(day.date)}.</p>}
    </section>
    <section className="panel"><div className="heading"><h2>Units sold by SKU</h2><small>{dateLabel(day.date)}</small></div>
      <ol className="product-bars">{products.map(product=><li key={product.id}><div><span>{product.name}</span><b>{product.sold} units</b></div>
        <div className="product-track" aria-hidden="true"><i style={{width:100*product.sold/highest+'%'}}/></div></li>)}</ol>
    </section></div>;
}

export default function Stockroom({settings, shop=settings.seller, initialDate, selectedSku, initialPolicy}) {
  const [key,setKey] = useState(initialPolicy);
  const selectedRow = useRef(null);
  const [seed,setSeed] = useState(1), [step,setStep] = useState(0);
  const [runs,setRuns] = useState(null), [error,setError] = useState('');
  const [playing,setPlaying] = useState(false);
  const [speed,setSpeed] = useState(1);
  function seek(next) {
    setPlaying(false);
    setStep(next);
  }
  const seller = sellers[shop];
  const comparisonKey = comparisonPolicies[key];
  useEffect(() => {
    let current = true;
    setPlaying(false); setRuns(null); setError(''); setStep(0);
    const world = makeWorld(seller.fixture,seed);
    Promise.all(policyEntries.map(async ([id,policy]) => [id, await simulate(seller.fixture,world,policy,undefined,settings)]))
      .then(pairs => {
        if (!current) return;
        setRuns(Object.fromEntries(pairs));
        if (initialDate) {
          setStep(Math.max(0, world.findIndex(d => d.date === initialDate)));
        }
      })
      .catch(e => {if(current) setError(e.message);});
    return () => {current=false;};
  },[seller,seed,settings,initialDate]);
  useEffect(() => {
    if (runs && selectedRow.current) selectedRow.current.focus();
  }, [runs, selectedSku]);
  const series = runs?.[key], day = series?.[step], end = series ? series.length-1 : 0;
  useEffect(() => {
    if (!playing || !day) return;
    if (step >= end) {setPlaying(false); return;}
    const timer = setTimeout(() => setStep(step + 1), 3000 / speed);
    return () => clearTimeout(timer);
  }, [playing, day, step, end, speed]);

  return <>
    <main className="inventory-replay"><div className="page-title"><div><h1>Inventory simulator</h1><p>{seller.place} · {seller.category} · {seller.scenario}</p></div>
    <div className="run-fields">
      <label>Seller<select aria-label="Seller" value={shop} onChange={e=>{location.hash=sellerLink('/inventory/replay',e.target.value,day ? {date:day.date} : {});}}>{sellers.map((s,i)=><option key={s.name} value={i}>{s.name}</option>)}</select></label>
      <label>Decision policy<select aria-label="Decision policy" value={key} onChange={e=>setKey(e.target.value)}>{policyEntries.map(([k,p])=><option value={k} key={k}>{p.label}</option>)}</select></label>
      <label>Seed<select aria-label="Seed" value={seed} onChange={e=>setSeed(Number(e.target.value))}>{seller.fixture.seeds.map(n=><option key={n}>{n}</option>)}</select></label>
    </div></div>
    <QuickGuide/>
    {day && <section className="replay-deck" aria-label="Replay controls">
      <div className="replay-clock"><span>Simulated trading day</span>
        <h2><time dateTime={day.date}>{dateLabel(day.date)} {day.date.slice(0,4)}</time></h2>
        <small>{playing ? 'Playing' : step === end ? 'Complete' : 'Paused'} · Day {step+1} of {end+1}</small>
      </div>
      <div className="replay-transport"><div className="replay-buttons">
        <button className="play-action" onClick={()=>{if(step===end)setStep(0);setPlaying(!playing);}}><span aria-hidden="true">{playing?'Ⅱ':'▶'}</span>{playing?'Pause':step===end?'Play again':'Play replay'}</button>
        <button disabled={step===end} onClick={()=>seek(step+1)}>Next day</button>
        <button disabled={step===end} onClick={()=>seek(end)}>Finish run</button>
        <button onClick={()=>seek(0)}>Reset</button>
        <label>Speed<select aria-label="Speed" value={speed} onChange={e=>setSpeed(Number(e.target.value))}>{[1,2,4].map(n=><option value={n} key={n}>{n}×</option>)}</select></label>
      </div>
      <input className="replay-slider" aria-label="Replay day" aria-valuetext={'Day '+(step+1)+' of '+(end+1)+', '+dateLabel(day.date)} type="range" min="1" max={end+1} value={step+1} onChange={e=>seek(Number(e.target.value)-1)}/>
      <div className="replay-range"><span>{dateLabel(series[0].date)}</span><span>{dateLabel(series[end].date)}</span></div>
      <ReplayShortcuts fixture={seller.fixture} series={series} step={step} seek={seek}/>
      </div>
    </section>}
    {day && <dl className="kpi-strip">{[
      ['Cumulative cost',cash(day.cost),'Through '+dateLabel(day.date)],
      ['Units ordered',day.ordered,'All three SKUs'],
      ['Demand filled',day.demand?(100*day.sold/day.demand).toFixed(1)+'%':'No demand','Target ≥ '+settings.fillTarget+'%'],
      ['Stockout rate',(100*day.downtime/day.skuDays).toFixed(1)+'%',day.downtime+' SKU-days · target ≤ '+settings.stockoutTarget+'%']
    ].map(([label,value,note])=><div key={label}><dt>{label}</dt><dd>{value}</dd><small>{note}</small></div>)}</dl>}
    {error && <p role="alert">{error}</p>}{!day && !error && <p role="status">Preparing replay…</p>}
    {day && <>
    <DemandStockChart key={selectedSku} series={series} seller={seller} initialSku={selectedSku} step={step} seek={seek} formatDate={dateLabel}
      policyLabel={policies[key].label} primaryIsFixed={key==='fixed'}
      comparison={comparisonKey && {label:policies[comparisonKey].label, series:runs[comparisonKey]}}/>
    <div className="analytics-grid"><section className="panel"><div className="heading"><div><h2>Cumulative inventory cost</h2></div><span>{dateLabel(day.date)} 2026</span></div>
    <CostChart runs={runs} entries={policyEntries} selected={key} step={step} formatDate={dateLabel}/>
    </section><section className="panel"><DemandChart day={day} target={settings.fillTarget}/></section></div>
    <TradingActivity series={series} step={step} seller={seller}/>
    <section className="panel decision-sheet"><div className="heading"><h2>Daily SKU decisions</h2><ReplayOrderExport shop={shop} scenario={seller.fixture.id} seed={seed} runs={{[key]:series}}/></div>
    <div className="scroll" role="region" tabIndex="0" aria-label="Daily SKU decisions"><table><thead><tr>{['Product','Available','Sold','Remaining','Arrived','Ordered'].map(v=><th scope="col" key={v}>{v}</th>)}</tr></thead>
    <tbody>{day.rows.map((r,i)=><tr key={r.id} ref={r.id===selectedSku ? selectedRow : undefined}
      tabIndex={r.id===selectedSku ? -1 : undefined}>
      <th scope="row">{seller.items[i]}<small>SKU {r.id} · {r.paused?'Listing paused':r.remaining===0?'Sold out at close':'In stock'}</small></th>
      {[r.available,r.sold,r.remaining,r.arrived].map((v,j)=><td key={j}>{v}</td>)}
      <td><b>{r.order}</b>{r.proposed!==r.order && <small>{r.proposed} proposed</small>}<small>{r.reason}</small></td>
    </tr>)}</tbody></table></div>
    <a className="overview-return" href={sellerLink('/',shop,selectedSku ? {focusSku:selectedSku} : {})}>← Back to stock overview</a>
    <details><summary>How {policies[key].label} works</summary><p>{explanations[key]}</p></details></section>
    <section className="panel"><h2>Scoreboard through {dateLabel(day.date)}</h2><div className="scroll"><table><thead><tr><th>Policy</th><th>Total cost</th><th>Stockout SKU-days</th><th>Units ordered</th></tr></thead><tbody>{policyEntries.map(([k,p])=><tr key={k}><th>{p.label}</th><td>{cash(runs[k][step].cost)}</td><td>{runs[k][step].downtime}</td><td>{runs[k][step].ordered}</td></tr>)}</tbody></table></div></section>
    <details><summary>Scenario assumptions and scoring</summary><p>Fictional sellers. The replay uses the repository’s {seller.fixture.id} fixture. SKU A, B and C deliveries take 5, 7 and 10 days respectively. Orders are subject to supplier caps. A stockout SKU-day means zero listing stock at day end or a forced closure. Total cost includes lost margin on unfilled simulated demand, RM0.05 per unit held overnight and RM20 per order. Policies see observed sales and inventory, while the evaluator scores hidden demand.</p></details></>}</main></>;
}
