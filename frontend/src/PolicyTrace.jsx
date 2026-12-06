import React, {useEffect, useState} from 'react';
import {reportUrl} from './reportMode.js';
import './policyTrace.css';

const source = 'https://github.com/evan-2005/ILMU-AI/blob/c7954b9ca89300fe529f5ee5d787a00c55fb0338/';
const run = 'https://github.com/evan-2005/ILMU-AI/blob/af5bf2c/runs/S3-seed-1-baselines-9c31b7c1.json';
const products = {A:'Face cleanser', B:'Lip tint', C:'Sunscreen'};
const shortDate = new Intl.DateTimeFormat('en-GB',{day:'numeric',month:'short',timeZone:'UTC'});
const displayDate = value => shortDate.format(new Date(value + 'T00:00:00Z'));

function LogEntry({label, children, href, reference}) {
  return <li><div><strong>{label}</strong><p>{children}</p></div><a href={href} target="_blank" rel="noreferrer">{reference}</a></li>;
}

export default function PolicyTrace({children}) {
  const [data,setData] = useState(null);
  const [error,setError] = useState('');
  const [index,setIndex] = useState(0);
  const [sku,setSku] = useState('C');
  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        const response = await fetch(reportUrl('policy'), {signal:controller.signal});
        if (!response.ok) throw Error('Could not load the recorded policy decisions.');
        const result = await response.json();
        setIndex(Math.max(0,result.days.findIndex(day => day.date==='2026-12-02')));
        setData(result);
      } catch (err) { if (!controller.signal.aborted) setError(err.message); }
    }
    load();
    return () => controller.abort();
  }, []);

  if (!data) return <main><h1>Policy trace</h1>{children}<p role={error?'alert':'status'}>{error || 'Loading the decision trace…'}</p></main>;
  const day = data.days[index];
  const d = day.decisions[sku];
  const history = data.days.slice(Math.max(0,index-14),index);
  const max = Math.max(1,...history.map(row => row.decisions[sku].sold));
  const question = d.question==='lead_time'?'delivery lead time':'supplier cap';
  return <main className="policy-trace">
    <div className="page-title"><div><h1>Policy trace</h1><p>Seri Studio · Campaign transfer · Seed {data.seed} · Registered delivery</p></div>
    <label>Product<select value={sku} onChange={e=>setSku(e.target.value)}>
      {Object.entries(products).map(([id,name])=><option key={id} value={id}>{name} · SKU {id}</option>)}</select></label></div>
    {children}
    <section className="panel trace-time"><div className="heading"><h2>{displayDate(day.date)} 2026</h2><span>Day {index+1} of {data.days.length}</span></div>
      <label>Decision date<input type="range" min="1" max={data.days.length} value={index+1} aria-valuetext={day.date} onChange={e=>setIndex(Number(e.target.value)-1)}/></label>
      <div className="axis"><span>{displayDate(data.days[0].date)}</span><span>{displayDate(data.days.at(-1).date)}</span></div></section>
    <div className="trace-grid">
      <section className="panel trace-result"><h2>Replenishment decision</h2><strong>{d.proposal}<small> units proposed</small></strong>
      <p>{d.accepted} units accepted · Listing {d.pause?'paused':'active'}</p>
      <dl>{[['Opening stock',d.stock+' units'],['Confirmed inbound',d.inbound+' units'],['Lead time',d.lead===null?'Awaiting reply':d.lead+' days'],['Supplier cap',d.cap===null?'Awaiting reply':d.cap+' units']].map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl></section>
      <section className="panel trace-evidence"><h2>Observed sales</h2><p>{d.mean===null?'No usable ordinary-day sales yet':d.mean.toFixed(2)+' units/day across '+d.samples+' eligible '+(d.samples===1?'day':'days')}</p>
      {history.length>0 && <><div className="trace-bars" role="img" aria-label={'Prior daily sales: '+history.map(row=>displayDate(row.date)+', '+row.decisions[sku].sold+' units'+(row.decisions[sku].eligible?'':' excluded')).join('; ')}>
        {history.map(row=><div key={row.date} title={displayDate(row.date)+' · '+row.decisions[sku].sold+' units · '+(row.decisions[sku].eligible?'eligible':'excluded')} className={row.decisions[sku].eligible?'eligible':''} style={{height:Math.max(2,100*row.decisions[sku].sold/max)+'%'}}/>)}</div>
      <div className="axis"><span>{displayDate(history[0].date)}</span><span>{displayDate(history.at(-1).date)}</span></div>
      <small>Blue marks ordinary days with stock available throughout. The estimate excludes campaign and stock-constrained days.</small></>}</section>
    </div>
    <section className="panel"><div className="heading"><h2>Decision log</h2><span>Deterministic policy</span></div>
    <ol className="trace-log"><LogEntry label="Check supplier terms" href={source+'policy/__init__.py#L62-L68'} reference="Policy · L62–68">
      {d.question?'Requested '+question+' from the seller. Replenishment waits for a reply.':'Seller disclosed a '+d.lead+'-day lead and a '+d.cap+'-unit cap.'}</LogEntry>
      {!d.question && <LogEntry label="Estimate ordinary demand" href={source+'estimator/__init__.py#L30-L41'} reference="Estimator · L30–41">
        {d.samples===0?'No eligible sales in the prior 14 calendar days.':d.samples+' eligible sales days yield '+d.mean.toFixed(2)+' units per day.'}</LogEntry>}
      {!d.question && d.mean!==null && <LogEntry label="Project lead-time coverage" href={source+'policy/__init__.py#L73-L93'} reference="Policy · L73–93">
        {d.stock} opening units and {d.inbound} confirmed inbound units enter a {2*d.lead}-day projection. {d.lift===null?'Campaign lift is unknown; the policy uses ordinary demand.':'Learned campaign demand is '+Number(d.lift.toFixed(2))+'× ordinary demand.'}</LogEntry>}
      <LogEntry label="Record order" href={run} reference="Saved run">{d.reason} · Proposed {d.proposal} units; accepted {d.accepted} units.</LogEntry>
    </ol></section>
  </main>;
}
