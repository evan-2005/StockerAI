import React, {useEffect, useRef, useState} from 'react';
import {sellers} from './sellers';
import {sellerLink} from './sellerNavigation';
import {makeWorld, policies, simulate} from './simulation';
import {modelUrl, remotePolicy} from './model';
import {CostChart, DemandChart} from './Charts';
import {ReplayOrderExport} from './OrderExport';
import './comparison.css';

const money = new Intl.NumberFormat('en-MY', {style:'currency', currency:'MYR'});
const dateFormat = new Intl.DateTimeFormat('en-GB', {day:'numeric', month:'short', timeZone:'UTC'});
const formatDate = date => dateFormat.format(new Date(date + 'T00:00:00Z'));
const usualPolicy = policies.usual;

function PolicyPanel({name,day,seller,target,model=false}) {
  return <section className="policy-panel"><h2>{name}</h2>
    <dl><div><dt>Stockout SKU-days</dt><dd>{day.downtime}</dd></div><div><dt>Units ordered</dt><dd>{day.ordered}</dd></div></dl>
    <DemandChart day={day} target={target}/>
    <div className="scroll"><table><caption>Decisions · {formatDate(day.date)}</caption><thead><tr><th>SKU</th><th>Sold</th><th>Proposed</th>{model && <th>After sizing</th>}<th>Ordered</th></tr></thead>
    <tbody>{day.rows.map((r,i)=><tr key={r.id}><th>{seller.items[i]}</th><td>{r.sold}</td><td>{r.proposed}</td>{model && <td>{r.requested}</td>}<td>{r.order}<small>{r.reason}</small></td></tr>)}</tbody></table></div>
    {model && <details className="decision-source"><summary>How to read this log</summary>
      <p>Proposed is the quantity returned by the decision service. After sizing applies the seller’s order multiplier. Ordered is what entered the delivery schedule after supplier and seller limits.</p>
      <a href="https://github.com/evan-2005/ILMU-AI/blob/6a387e1/frontend/src/model.js#L15-L32">Model request and response</a>
      <a href="https://github.com/evan-2005/ILMU-AI/blob/6a387e1/frontend/src/settings.js#L25-L34">Order guardrails</a>
    </details>}</section>;
}

function ComparisonReplay({baseline,challenger,live,running,seller,seed,target}) {
  const policyEntries = [
    ['baseline',{label:'Fixed reorder baseline',color:'#475d73'}],
    [live?'model':'usual',{label:live?'Agentic model':usualPolicy.label,color:'#12604a'}]
  ];
  const runs = {baseline,[policyEntries[1][0]]:challenger};
  const last = Math.min(baseline.length,challenger.length)-1;
  const [cursor,setCursor] = useState(live ? 0 : last);
  const [playing,setPlaying] = useState(running);
  const [stride,setStride] = useState(1);
  const [speed,setSpeed] = useState(1);
  const [layout,setLayout] = useState('overlay');
  const [hidden,setHidden] = useState(null);
  const [swapped,setSwapped] = useState(false);
  const visible = policyEntries.filter(([key])=>key!==hidden);
  if (swapped) visible.reverse();
  const split = layout==='split' && visible.length===2;
  const index = Math.min(cursor,last);
  const day = baseline[index];

  useEffect(() => {
    if (!playing || (running && cursor+stride>last)) return;
    if (cursor>=last) {setPlaying(false);return;}
    const timer=setTimeout(()=>setCursor(Math.min(last,cursor+stride)),1000/speed);
    return ()=>clearTimeout(timer);
  },[playing,running,cursor,stride,last,speed]);

  function seek(index) {
    setPlaying(false);
    setCursor(index);
  }
  function togglePlayback() {
    if (!playing && cursor>=last && !running) setCursor(0);
    setPlaying(value=>!value);
  }
  if (!day) return <p role="status">Waiting for the first completed model day…</p>;
  const domain={last,peak:Math.max(1,baseline[last].cost,challenger[last].cost)};
  const groups=split ? visible.map(entry=>[entry]) : [visible];

  return <><section className="panel replay-panel" aria-labelledby="replay-title">
    <div className="replay-header"><h2 id="replay-title">Cumulative inventory cost</h2>
      <div className="replay-date"><strong>{formatDate(day.date)}</strong><span>Day {index+1} of {baseline.length}</span></div></div>
    <div className="cost-display">
      <div className="cost-policies" role="group" aria-label="Visible policies">{policyEntries.map(([key,policy])=>
        <label key={key}><input type="checkbox" aria-label={'Show '+policy.label} checked={key!==hidden} disabled={hidden!==null && key!==hidden}
          onChange={event=>setHidden(event.target.checked?null:key)}/>
          <span><i style={{background:policy.color}}/>{policy.label}</span>{key!==hidden && <strong>{money.format(runs[key][index].cost)}</strong>}</label>)}</div>
      <div className="cost-layout" role="group" aria-label="Chart layout">
        <button aria-pressed={!split} onClick={()=>setLayout('overlay')}>Overlay</button>
        <button aria-pressed={split} disabled={visible.length<2} onClick={()=>setLayout('split')}>Side by side</button>
        {split && <button onClick={()=>setSwapped(value=>!value)}>Swap sides</button>}</div>
    </div>
    <div className={'cost-plots'+(split?' split':'')}>{groups.map(entries=><div className="cost-pane" key={entries[0][0]}>
      {split && <h3>{entries[0][1].label}</h3>}
      <CostChart runs={runs} entries={entries} selected={entries[0][0]} step={index} formatDate={formatDate} domain={domain} onSeek={seek}/>
    </div>)}</div>
    {index<last && <small className="chart-note">Dashed lines show completed days after the selected date.</small>}
    <div className="replay-track"><input type="range" aria-label="Replay day" aria-valuetext={formatDate(day.date)}
      min="1" max={last+1} value={index+1} disabled={last<1} onChange={e=>seek(Number(e.target.value)-1)}/></div>
    <div className="replay-controls"><div className="transport"><button type="button" className="primary" onClick={togglePlayback}
      disabled={last<1 && !running}>{playing?'Pause':'Play replay'}</button></div>
      <div className="replay-options"><label>Step<select aria-label="Replay step" value={stride} onChange={e=>setStride(Number(e.target.value))}><option value="1">Daily</option><option value="7">Weekly</option></select></label>
      <label>Speed<select aria-label="Playback speed" value={speed} onChange={e=>setSpeed(Number(e.target.value))}>{[0.5,1,2,4].map(rate=><option key={rate} value={rate}>{rate}×</option>)}</select></label></div></div>
  </section><div className={visible.length===2?'policy-pair':'baseline-detail'}>{visible.map(([key,policy])=>
    <PolicyPanel key={key} model={key==='model'} name={policy.label} day={runs[key][index]} seller={seller} target={target}/>)}</div>
    <ReplayOrderExport shop={sellers.indexOf(seller)} scenario={seller.fixture.id} seed={seed}
      runs={{baseline:baseline.slice(0,last+1),[policyEntries[1][0]]:challenger}}/>
  </>;
}

export default function ModelRoom({settings,shop=settings.seller}) {
  const [seed,setSeed] = useState(1);
  const [config,setConfig] = useState(null), [configError,setConfigError] = useState('');
  const [localRuns,setLocalRuns] = useState(null), [modelDays,setModelDays] = useState(null);
  const [runId,setRunId] = useState(0), [status,setStatus] = useState('Ready'), [error,setError] = useState('');
  const active = useRef(null);
  const seller = sellers[shop];
  const running = status==='Running';
  const live = modelDays!==null && (running || modelDays.length>0);

  useEffect(() => {
    const load = new AbortController();
    async function configure() {
      try {
        const response = await fetch('./model-config.json',{cache:'no-store',signal:load.signal});
        if (!response.ok) throw Error('Model configuration unavailable');
        const data = await response.json();
        setConfig({endpoint:modelUrl(data.decisionEndpoint,location.origin), app:modelUrl(data.modelAppUrl,location.origin)});
      } catch(e) {if (!load.signal.aborted) setConfigError(e.message);}
    }
    configure();
    return () => {load.abort(); active.current?.abort();};
  }, []);

  useEffect(() => {
    let current = true;
    setLocalRuns(null); setModelDays(null); setStatus('Ready'); setError('');
    const world=makeWorld(seller.fixture,seed);
    Promise.all([policies.fixed,usualPolicy].map(policy=>simulate(seller.fixture,world,policy,undefined,settings)))
      .then(([baseline,usual])=>{if(current) setLocalRuns({baseline,usual});})
      .catch(e=>{if(current) setError(e.message);});
    return () => {current=false;};
  }, [seller,seed,settings]);

  async function run() {
    if (!config?.endpoint || active.current) return;
    const control = new AbortController();
    active.current = control;
    setModelDays([]); setRunId(id=>id+1); setStatus('Running'); setError('');
    try {
      await simulate(seller.fixture,makeWorld(seller.fixture,seed),remotePolicy(config.endpoint,control.signal,settings),day=>{
        if (!control.signal.aborted) setModelDays(days=>[...days,day]);
      },settings);
      if (!control.signal.aborted) setStatus('Complete');
    } catch(e) {if(!control.signal.aborted) {setError(e.message);setStatus('Interrupted');}}
    finally {if(active.current===control) active.current=null;}
  }
  function stop() {
    active.current?.abort();
    active.current=null;
    setStatus('Stopped');
  }
  return <main className="compare"><div className="page-title"><div><h1>Model sandbox</h1><p>{seller.name} · {seller.place} · {seller.scenario}</p></div><a href={sellerLink('/model',shop)}>Recorded comparison</a></div>
    <section className="panel toolbar"><label>Seller<select aria-label="Seller" value={shop} disabled={running} onChange={e=>{location.hash=sellerLink('/model/sandbox',e.target.value);}}>{sellers.map((s,i)=><option key={s.name} value={i}>{s.name} · {s.category}</option>)}</select></label>
      <label>Replay seed<select value={seed} disabled={running} onChange={e=>setSeed(+e.target.value)}>{seller.fixture.seeds.map(n=><option key={n}>{n}</option>)}</select></label>
      <div className="control"><span role="status">{live ? status+' · '+modelDays.length+' of '+localRuns.baseline.length+' days' : 'Simulated policy comparison'}</span>
        {config?.endpoint && (running ? <button onClick={stop}>Stop run</button> : <button className="primary" disabled={!localRuns} onClick={run}>{modelDays===null?'Run model comparison':'New model comparison'}</button>)}</div></section>
    {(error || configError) && <p role="alert">{error || configError}</p>}
    {localRuns && <ComparisonReplay key={shop+'-'+seed+'-'+runId+'-'+live} baseline={localRuns.baseline} challenger={live ? modelDays : localRuns.usual} live={live} running={running} seller={seller} seed={seed} target={settings.fillTarget}/>}
    {!config?.endpoint && <p className="policy-note">For a recorded decision with inventory, demand and supplier evidence, <a href={sellerLink('/evaluation/policy',shop)}>inspect the stock policy trace</a>.</p>}
    <p className="policy-note">Order sizing · {settings.level} · {settings.maxUnits} units per order · Paused listings {settings.holdPaused?'held':'eligible'} · <a href={sellerLink('/dashboard',shop)}>Edit settings</a></p>
    {config?.app && <p><a className="action" href={config.app} target="_blank" rel="noreferrer">Open model app</a></p>}
    <details><summary>{config?.endpoint ? 'Model connection' : 'Connect a model for side-by-side results'}</summary><p>Set <code>decisionEndpoint</code> in <code>frontend/public/model-config.json</code> to your decision API and publish the updated configuration. Each completed model day becomes available for replay.</p></details></main>;
}
