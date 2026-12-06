import React, {useState} from 'react';
import './demandStock.css';

export default function DemandStockChart({series, seller, initialSku, step, seek, formatDate, policyLabel, comparison, primaryIsFixed=false}) {
  const [product, setProduct] = useState(() => Math.max(0, seller.fixture.skus.findIndex(sku => sku.id === initialSku)));
  const [showComparison, setShowComparison] = useState(true);
  const rows = series.map(day => day.rows[product]);
  const row = rows[step];
  const last = rows.length - 1;
  const stockLines = [{label:policyLabel || 'Closing stock', rows, fixed:Boolean(comparison && primaryIsFixed)}];
  if (comparison) {
    stockLines.push({label:comparison.label, rows:comparison.series.map(day => day.rows[product]), fixed:!primaryIsFixed});
  }
  const visibleLines = showComparison ? stockLines : stockLines.slice(0,1);
  const peak = Math.max(...rows.map(r => r.demand), ...stockLines.map(line => Math.max(...line.rows.map(r => r.closingStock))));
  const top = Math.max(4, Math.ceil(peak / 4) * 4);
  const x = i => 100 * i / Math.max(1, last);
  const y = units => 98 - 96 * units / top;
  const stockPoints = line => line.rows.map((r,i) => x(i) + ',' + y(r.closingStock)).join(' ');
  const demandBars = rows.map((r, i) => 'M' + x(i) + ',98V' + y(r.demand)).join(' ');
  const date = formatDate(series[step].date);
  const amounts = visibleLines.map(line => line.label + ': ' + line.rows[step].closingStock + ' left, ' + line.rows[step].sold + ' sold');
  const reading = date + ', ' + row.demand + ' wanted. ' + amounts.join('. ');

  function pickDay(event) {
    const bounds = event.currentTarget.getBoundingClientRect();
    seek(Math.max(0, Math.min(last, Math.round(last * (event.clientX - bounds.left) / bounds.width))));
  }

  return <section className="panel demand-stock" id="demand-and-stock" aria-labelledby="demand-stock-title">
    <div className="heading"><div><h2 id="demand-stock-title">Demand and stock</h2>
      <p>{comparison ? 'Both rules face the same daily demand. Each line shows what would be left on the shelf after sales that day.' : 'Demand counts the items people wanted to buy. Closing stock counts the items left on the shelf at the end of the day.'}</p></div>
      <label>Product<select value={product} onChange={e => setProduct(Number(e.target.value))}>
        {seller.items.map((name, i) => <option key={name} value={i}>{name}</option>)}</select></label></div>
    <div className="stock-legend"><span><i className="demand-key"/>Daily demand</span>
      {stockLines.map((line,i) => i === 0
        ? <span key={line.label}><i className={line.fixed?'fixed-stock-key':'stock-key'}/>{line.label}</span>
        : <label key={line.label}><input type="checkbox" checked={showComparison} onChange={e=>setShowComparison(e.target.checked)} aria-label={'Show '+line.label}/>
            <i className={line.fixed?'fixed-stock-key':'stock-key'}/>{line.label}</label>)}
      <small>Units</small></div>
    <div className="stock-plot"><div className="stock-scale" aria-hidden="true">
      {[top,top/2,0].map(n => <span key={n} style={{top:y(n)+'%'}}>{n}</span>)}</div>
      <svg role="img" aria-label={seller.items[product]+' daily demand and closing stock. '+reading} viewBox="0 0 100 100" preserveAspectRatio="none" onClick={pickDay}>
        {[top,top/2,0].map(n => <line key={n} x1="0" x2="100" y1={y(n)} y2={y(n)} stroke="#dce1e2" strokeDasharray="3 4" vectorEffect="non-scaling-stroke"/>)}
        <path d={demandBars} fill="none" stroke="#207aaa" strokeWidth={65/rows.length}/>
        {[...visibleLines].sort((a,b)=>Number(a.fixed)-Number(b.fixed)).map(line=>
          <polyline key={line.label} points={stockPoints(line)} fill="none" stroke={line.fixed?'#a44b22':'#263a3b'} strokeWidth="2" strokeDasharray={line.fixed?'6 4':undefined} strokeLinejoin="round" vectorEffect="non-scaling-stroke"/>)}
        <line x1={x(step)} x2={x(step)} y1="0" y2="100" stroke="#805926" strokeDasharray="4 3" vectorEffect="non-scaling-stroke"/>
      </svg>
      <div className="stock-dates"><span>{formatDate(series[0].date)}</span><span>{formatDate(series[Math.floor(last/2)].date)}</span><span>{formatDate(series[last].date)}</span></div>
    </div>
    <label className="timeline">Replay day {step+1} of {series.length} · {date}
      <input type="range" aria-label="Demand and stock day" aria-valuetext={'Day '+(step+1)+', '+reading} min="1" max={series.length} value={step+1} onChange={e=>seek(Number(e.target.value)-1)}/></label>
    <div className="stock-reading"><p><strong>{row.demand}</strong> wanted{row.paused && ' · Listing paused'}</p>
      {visibleLines.map(line => <p key={line.label}><span>{line.label}</span><strong>{line.rows[step].closingStock}</strong> left · {line.rows[step].sold} sold</p>)}
    </div>
  </section>;
}
