import React, {useEffect, useId, useRef, useState} from 'react';
import {shortDate} from './WeekActivity';

export function InfoTip({label, children}) {
  const id = useId();
  const [position,setPosition] = useState(null);
  const anchor = useRef(null);
  const open = position !== null;
  function show() {
    const box = anchor.current.getBoundingClientRect();
    const width = Math.min(260, window.innerWidth - 24);
    setPosition({width, left:Math.max(12, Math.min(box.left, window.innerWidth - width - 12)),
      ...(window.innerHeight - box.bottom >= 140 ? {top:box.bottom + 5} : {bottom:window.innerHeight - box.top + 5})});
  }
  useEffect(() => {
    if (!open) return;
    const close = () => setPosition(null);
    const outside = e => {if (!anchor.current?.contains(e.target)) close();};
    document.addEventListener('pointerdown',outside);
    window.addEventListener('resize',close);
    window.addEventListener('scroll',close,true);
    return () => {
      document.removeEventListener('pointerdown',outside);
      window.removeEventListener('resize',close);
      window.removeEventListener('scroll',close,true);
    };
  }, [open]);
  return <span className="week-hint" ref={anchor}
    onPointerEnter={e => {if (e.pointerType === 'mouse') show();}}
    onPointerLeave={e => {if (e.pointerType === 'mouse') setPosition(null);}}
    onBlur={() => setPosition(null)} onKeyDown={e => {if (e.key === 'Escape') setPosition(null);}}>
    <button type="button" aria-label={label} aria-expanded={open} aria-describedby={open ? id : undefined}
      onFocus={e => {if (e.target.matches(':focus-visible')) show();}}
      onClick={show}>ⓘ</button>
    {open && <span className="week-hint-text" role="tooltip" id={id} style={position}>{children}</span>}
  </span>;
}

const colors = {demand:'#207aaa', sold:'#42634e', stock:'#34667a', order:'#745477', threshold:'#687169'};
const formatNumber = new Intl.NumberFormat('en-MY', {maximumFractionDigits:2});
const formatMoney = new Intl.NumberFormat('en-MY', {minimumFractionDigits:2, maximumFractionDigits:2});
const x = (i, count) => (2 + 96 * i / (count - 1)) + '%';

function Plot({label, unit, series, index, count, ceiling, floor = 0, format = formatNumber, children}) {
  const points = line => line.fullRange ? line.values : line.values.slice(0,index+1);
  const y = value => (90 - 80 * (value - floor) / (ceiling - floor)) + '%';
  return <div className="week-plot">
    <div className="week-plot-top">
    <div className="week-plot-head"><h4>{label} <small>{unit}</small></h4>{children}</div>
    <ul className="week-series">{series.map(line => <li key={line.name}>
      <i style={{borderColor:line.color, borderTopStyle:line.dashed ? 'dashed' : 'solid'}}/>
      {line.name} <b>{line.values[index] == null ? '—' : format.format(line.values[index])}</b>
    </li>)}</ul>
    </div>
    <div className="week-plot-body">
      <span className="week-scale" aria-hidden="true"><span>{formatNumber.format(ceiling)}</span><span>{formatNumber.format(floor)}</span></span>
      <svg role="img" aria-label={label + ', selected day ' + (index + 1) + '. ' + series.map(s =>
        s.name + ': ' + format.format(s.values[index])).join('. ')}>
        {[floor,(floor+ceiling)/2,ceiling].map(tick => <line key={tick} x1="2%" x2="98%" y1={y(tick)} y2={y(tick)} stroke="var(--line)"/>)}
        <line x1={x(index,count)} x2={x(index,count)} y1="4%" y2="95%" stroke="#8996a3" strokeDasharray="2 3"/>
        {series.map(line => <g key={line.name} stroke={line.color} shapeRendering="geometricPrecision">
          {points(line).map((value,i) => value == null ? null : <g key={i}>
            {i > 0 && line.values[i-1] != null && <line x1={x(i-1,count)} y1={y(line.values[i-1])}
              x2={x(i,count)} y2={y(value)} strokeWidth={line.dashed ? 1.8 : 2.5} strokeDasharray={line.dashed ? '5 4' : undefined}/>}
            {i === index && <circle cx={x(i,count)} cy={y(value)} r={line.dashed ? 4 : 3}
              strokeWidth={line.dashed ? 1.5 : 1} fill={line.dashed ? 'white' : line.color}/>}
          </g>)}
        </g>)}
      </svg>
    </div>
  </div>;
}

export default function WeekChart({days, week, index, fixed}) {
  const common = {index,count:days.length};
  const both = [...week.fixed,...week.agent];
  const inventoryMax = Math.max(10,...week.judgeDemand,...both.flatMap(d => [d.closing,d.ordered,d.sold]));
  const amounts = both.flatMap(d => [Number(d.profit),Number(d.cost)]);
  const profitMin = Math.floor(Math.min(0,...amounts));
  const profitMax = Math.ceil(Math.max(1,...amounts));
  const dates = <div className="week-chart-dates" aria-hidden="true">
    {[0,Math.floor((days.length-1)/2),days.length-1].map(i => <span key={i}>{shortDate(days[i].date)}</span>)}
  </div>;
  return <>
    <section className="week-metric"><Plot {...common} label="Inventory" unit="units" ceiling={inventoryMax} series={[
      {name:'Units sold',color:colors.sold,values:days.map(d => d.sold)},
      {name:'At close',color:colors.stock,values:days.map(d => d.closing)},
      {name:'Ordered',color:colors.order,values:days.map(d => d.ordered)},
      ...(fixed ? [{name:'Reorder point',color:colors.threshold,dashed:true,fullRange:true,values:days.map(() => 10)}] : []),
      {name:'Actual demand',color:colors.demand,dashed:true,fullRange:true,values:week.judgeDemand}]}>
      <InfoTip label="About inventory">Actual demand counts the units buyers wanted. Units sold counts the units they bought.</InfoTip>
    </Plot>{dates}</section>
    <section className="week-metric"><Plot {...common} label="Performance" unit="cumulative RM" format={formatMoney} floor={profitMin} ceiling={profitMax} series={[
      {name:'Seller profit',color:colors.stock,values:days.map(d => Number(d.profit))},
      {name:'Stock decision cost',color:colors.order,values:days.map(d => Number(d.cost))}]}/>{dates}
    </section>
  </>;
}
