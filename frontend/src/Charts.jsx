import React, {useEffect, useState} from 'react';

const compact = new Intl.NumberFormat('en-MY',{notation:'compact',maximumFractionDigits:1});
const ringgit = new Intl.NumberFormat('en-MY',{style:'currency',currency:'MYR'});

export function DemandChart({day,target}) {
  const filled = day.demand ? 100 * day.sold / day.demand : null;
  const segments = 30;
  const lit = Math.round((filled ?? 0) * segments / 100);
  return <figure className="demand-chart">
    <figcaption>Demand fulfilled</figcaption>
    <div className="fill-gauge">
      <svg viewBox="0 0 220 115" aria-hidden="true">{Array.from({length:segments},(_,i)=>
        <line key={i} x1="13" y1="106" x2="35" y2="106" transform={'rotate('+180*i/(segments-1)+' 110 106)'}
          stroke={i<lit?'#273339':'#dce1e1'} strokeWidth="6" strokeLinecap="round"/>)}</svg>
      <strong>{filled===null?'No demand':filled.toFixed(1)+'%'}</strong>
    </div>
    <dl><div><dt>Units sold</dt><dd>{day.sold.toLocaleString()}</dd></div>
      <div><dt>Unfilled units</dt><dd>{(day.demand-day.sold).toLocaleString()}</dd></div>
      <div><dt>Fill-rate target</dt><dd>{target}%</dd></div></dl>
  </figure>;
}

export function CostChart({runs,entries,selected,step,formatDate,domain,onSeek}) {
  const [inspect,setInspect] = useState(null);
  const last = domain?.last ?? Math.min(...entries.map(([key])=>runs[key].length))-1;
  const peak = domain?.peak ?? Math.max(1,...entries.map(([key])=>runs[key][last].cost));
  const focused = inspect===null ? step : Math.min(last,inspect);
  const series = runs[selected];
  const opening = series[0];
  useEffect(()=>setInspect(null),[selected,step,opening]);
  const reading = entries.map(([key,policy])=>policy.label+' '+ringgit.format(runs[key][focused].cost)).join(', ');
  const x = i => 2+96*i/Math.max(1,last);
  const y = cost => 96-92*cost/peak;
  const color = i => entries[i][1].color ?? (entries[i][0]===selected ? '#1675ad' : ['#596165','#8b7652','#707b8c','#5b7743'][i%4]);
  const points = (key,from,to) => runs[key].slice(from,to+1).map((day,i)=>x(i+from)+','+y(day.cost)).join(' ');
  function inspectPoint(event) {
    const bounds=event.currentTarget.getBoundingClientRect();
    const fraction=((event.clientX-bounds.left)/bounds.width-.02)/.96;
    const index=Math.max(0,Math.min(last,Math.round(last*fraction)));
    if (onSeek && event.currentTarget.hasPointerCapture(event.pointerId)) onSeek(index);
    else setInspect(index);
  }
  function inspectKey(event) {
    const offsets={ArrowLeft:-1,ArrowDown:-1,ArrowRight:1,ArrowUp:1};
    if (event.key==='Escape') {setInspect(null); return;}
    if (!(event.key in offsets) && event.key!=='Home' && event.key!=='End') return;
    event.preventDefault();
    const current=onSeek ? step : focused;
    const next=event.key==='Home'?0:event.key==='End'?last:current+offsets[event.key];
    const index=Math.max(0,Math.min(last,next));
    if (onSeek) {setInspect(null);onSeek(index);}
    else setInspect(index);
  }
  return <div className="cost-chart">
    {!onSeek && <><div className="cost-headline"><strong>{ringgit.format(series[step].cost)}</strong><span>{entries.find(([key])=>key===selected)[1].label}</span></div>
    <div className="chart-legend">{entries.map(([key,policy],i)=><span key={key}><i style={{background:color(i)}}/>{policy.label}</span>)}</div></>}
    <div className="plot" role="slider" tabIndex={0} aria-label="Inspect daily policy costs"
      aria-valuemin={1} aria-valuemax={last+1} aria-valuenow={focused+1} aria-valuetext={formatDate(series[focused].date)+', '+reading}
      onFocus={()=>setInspect(onSeek ? null : step)} onBlur={()=>setInspect(null)} onKeyDown={inspectKey}
      onPointerMove={inspectPoint} onPointerDown={event=>{
        if (onSeek) event.currentTarget.setPointerCapture(event.pointerId);
        inspectPoint(event);
      }} onPointerLeave={()=>setInspect(null)}>
      <div className="plot-scale">{[peak,peak/2,0].map(v=><span key={v}>{compact.format(v)}</span>)}</div>
      <svg viewBox="0 0 100 100" preserveAspectRatio="none" role="img" aria-label={'Cumulative inventory cost in ringgit, '+formatDate(series[0].date)+' to '+formatDate(series[last].date)+'. Selected '+formatDate(series[step].date)+', '+ringgit.format(series[step].cost)+'.'}>
        {[4,50,96].map(v=><line key={v} x1="0" x2="100" y1={v} y2={v} stroke="#dce1e2" strokeDasharray="3 4" vectorEffect="non-scaling-stroke"/>)}
        {entries.map(([key],i)=><g key={key} fill="none" stroke={color(i)}>
          {step<last && <polyline points={points(key,step,last)} strokeWidth="1.5" opacity=".68" strokeDasharray="4 3" vectorEffect="non-scaling-stroke"/>}
          <polyline points={points(key,0,step)} strokeWidth={key===selected?2.8:1.8} vectorEffect="non-scaling-stroke"/>
        </g>)}
        <line x1={x(focused)} x2={x(focused)} y1="1" y2="98" stroke="#7e888b" strokeDasharray="2 3" vectorEffect="non-scaling-stroke"/>
      </svg>
      {entries.map(([key],i)=><i key={key} className="end-dot" style={{left:x(focused)+'%',top:y(runs[key][focused].cost)+'%',background:color(i)}}/>)}
      {inspect!==null && <div className="cost-tooltip" style={focused<=last/2?{right:'1%'}:{left:'1%'}}>
        <strong>{formatDate(series[focused].date)}</strong>{entries.map(([key,policy])=><div key={key}><span>{policy.label}</span><b>{ringgit.format(runs[key][focused].cost)}</b></div>)}</div>}
    </div>
    <div className="chart-dates"><span>{formatDate(series[0].date)}</span>{last>3 && <span>{formatDate(series[Math.floor(last/2)].date)}</span>}{last>0 && <span>{formatDate(series[last].date)}</span>}</div>
    {!onSeek && step<last && <small className="chart-note">Dashed lines show completed days after the replay cursor.</small>}
  </div>;
}
