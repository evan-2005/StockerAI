import React, {useEffect, useRef, useState} from 'react';
import {sellers} from './sellers';
import {makeWorld, policies, simulate} from './simulation';
import {sellerLink} from './sellerNavigation';

const art = ['household', 'beauty', 'accessories'];
const paths = {
  box: 'M3 7 12 2l9 5v10l-9 5-9-5z M3 7l9 5 9-5 M12 12v10 M7.5 4.5l9 5',
  search: 'M16 16l5 5 M18 10a8 8 0 1 1-16 0 8 8 0 1 1 16 0',
  arrow: 'M4 12h15 M14 6l6 6-6 6',
  shop: 'M3 10l2-6h14l2 6 M4 12v8h16v-8 M9 20v-6h6v6 M3 10q2 5 5 0 2 5 4 0 3 5 5 0 2 4 4 0',
  chart: 'M3 3v18h18 M7 15l4-5 4 2 6-8',
  calendar: 'M3 5h18v16H3z M7 3v4 M17 3v4 M3 10h18 M7 14h3 M14 14h3',
  layers: 'M2 8l10-5 10 5-10 5z M2 12l10 5 10-5 M2 16l10 5 10-5',
  trace: 'M5 6h14 M5 12h14 M5 18h14 M9 3v6 M15 9v6 M10 15v6',
  pin: 'M12 22s8-7 8-13a8 8 0 1 0-16 0c0 6 8 13 8 13z M15 9a3 3 0 1 1-6 0 3 3 0 1 1 6 0'
};
function Icon({name}) {
  return <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round"><path d={paths[name]}/></svg>;
}
export function SellerHeader({page,shop,overviewDate}) {
  const home = !page || page==='/';
  const replay = new URLSearchParams(location.hash.split('?')[1]);
  const returnToReplay = page === '/model/activity' && replay.has('review') ? {review:replay.get('through') || replay.get('review'),
    ...(replay.has('pattern') ? {pattern:replay.get('pattern')} : {})} : {};
  const reviewDate = replay.get('review') || (page === '/inventory' && !replay.has('pattern') ? replay.get('date') : null);
  const agentReview = {pattern:replay.get('pattern') || 'steady', ...(reviewDate ? {review:reviewDate} : {})};
  const links = [
    ['Dashboard',sellerLink('/',shop),home],
    ['Inventory',sellerLink('/inventory',shop,home ? {date:overviewDate} : agentReview),page==='/inventory'],
    ['Live comparison',sellerLink('/model',shop,page === '/inventory' ? agentReview : returnToReplay),page==='/model' || page?.startsWith('/model/')],
    ['Evaluations',sellerLink('/comparison',shop),page==='/comparison' || page?.startsWith('/evaluation')],
    ['Settings',sellerLink('/dashboard',shop),page==='/dashboard']
  ];
  return <header className="market-header"><div className="seller-bar">
    <a className="market-brand" href={sellerLink('/',shop)} aria-label="Stocker home"><img src="/stocker-logo.svg" alt="Stocker" width="160" height="32"/></a>
    <span className="centre-label">Seller Centre</span>
  </div><div className="seller-nav-wrap"><nav className="seller-nav" aria-label="Seller navigation">{links.map(([label,href,active])=>
    <a key={label} href={href} aria-current={active?'page':undefined}>{label}</a>)}</nav></div></header>;
}

const dateLabel = value => new Date(value+'T00:00:00Z').toLocaleDateString('en-GB',{day:'numeric',month:'short',timeZone:'UTC'});
const total = (rows,key) => rows.reduce((sum,row)=>sum+row[key],0);
const needsReview = row => row.paused || row.remaining===0;

function RecentMovements({days,index,seller,shop}) {
  const movements = [];
  for (let i=index;i>=0 && movements.length<3;i--) {
    for (const [j,row] of days[i].rows.entries()) {
      for (const [label,quantity] of [['Ordered',row.order],['Received',row.arrived]]) {
        if (quantity && movements.length<3) movements.push({label,quantity,name:seller.items[j],sku:row.id,date:days[i].date});
      }
    }
  }
  return <section className="work-panel movements"><h2>Supplier activity</h2>
    {movements.length ? <ul>{movements.map(m=><li key={[m.date,m.sku,m.label].join('-')}>
      <span className="movement-icon" aria-hidden="true">{m.label==='Ordered'?'↗':'↙'}</span>
      <div><a href={sellerLink('/inventory/replay',shop,{sku:m.sku,detailDate:m.date})}>{m.name}</a><small>{m.label} {m.quantity} units</small></div>
      <time dateTime={m.date}>{dateLabel(m.date)}</time></li>)}</ul> : <p>No orders or deliveries recorded through {dateLabel(days[index].date)}.</p>}
  </section>;
}

export function TradingDayControl({days,index,onSelect}) {
  const last = days.length-1;
  return <div className="trading-control">
    <label htmlFor="trading-day">Trading day</label>
    <button aria-label="Previous trading day" disabled={index===0} onClick={()=>onSelect(days[index-1].date)}>‹</button>
    <input id="trading-day" type="date" value={days[index].date} min={days[0].date} max={days[last].date}
      onChange={e=>{if(e.target.value && e.target.validity.valid) onSelect(e.target.value);}}/>
    <button aria-label="Next trading day" disabled={index===last} onClick={()=>onSelect(days[index+1].date)}>›</button>
  </div>;
}

export function SellerHome({shop,settings,params}) {
  const seller = sellers[shop];
  const [days,setDays] = useState(null);
  const [error,setError] = useState('');
  const returnProduct = useRef(null);
  const focusSku = params.get('focusSku');
  useEffect(()=>{
    if (days && focusSku) returnProduct.current?.focus();
  },[days,focusSku]);
  useEffect(()=>{
    let current = true;
    simulate(seller.fixture,makeWorld(seller.fixture,1),policies.usual,undefined,settings)
      .then(result=>{if(current) setDays(result);})
      .catch(reason=>{if(current) setError(reason.message);});
    return ()=>{current=false;};
  },[seller,settings]);

  function updateView(changes) {
    location.replace(sellerLink('/',shop,changes));
  }
  const last = days ? days.length-1 : -1;
  const match = days?.findIndex(d=>d.date===params.get('date')) ?? -1;
  const index = match<0 ? last : match;
  const day = days?.[index];
  const period = params.get('period')==='14' ? 14 : 7;
  const reviewOnly = params.get('list')==='review';
  const windowMatch = days?.findIndex(d=>d.date===params.get('end')) ?? -1;
  const end = windowMatch>=index && windowMatch-index<period ? windowMatch : index;
  const windowDays = days?.slice(Math.max(0,end-period+1),end+1) || [];
  const dailySales = windowDays.map(item=>total(item.rows,'sold'));
  const peak = Math.max(1,...dailySales);
  const reviewCount = day?.rows.filter(needsReview).length || 0;
  const inventoryUrl = day && sellerLink('/inventory',shop,{date:day.date});
  const rows = (day?.rows || []).map((row,i)=>({...row,name:seller.items[i]}))
    .filter(row=>!reviewOnly || needsReview(row)).sort((a,b)=>Number(needsReview(b))-Number(needsReview(a)) || a.remaining-b.remaining);

  return <main className="seller-dash">
    <div className="work-title"><h1>Stock overview</h1>{day && <TradingDayControl days={days} index={index}
      onSelect={date=>updateView({date,end:date})}/>}</div>
    <div className="store-identity"><img src={'/catalog/'+art[shop]+'.webp'} alt="" width="48" height="48"/>
      <div><select aria-label="Active shop" value={shop} onChange={event=>{location.hash=sellerLink('/',event.target.value);}}>
        {sellers.map((entry,i)=><option key={entry.name} value={i}>{entry.name}</option>)}</select><p>{seller.place} · {seller.category}</p></div></div>
    {error ? <p role="alert">{error}</p> : !day ? <p role="status">Loading shop activity…</p> : <>
      <dl className="balance-strip">{[['Available at close','remaining'],['Units sold','sold'],['Units received','arrived'],['Units ordered','order']].map(([label,key])=>
        <div key={key}><dt>{label}</dt><dd>{total(day.rows,key)}</dd></div>)}</dl>
      <section className="work-panel product-ledger"><div className="section-heading"><h2>Product stock</h2><a href={inventoryUrl}>View inventory agent <Icon name="arrow"/></a></div>
        <div className="ledger-filters" role="group" aria-label="Filter product stock">{[[false,'All products',day.rows.length],[true,'Needs review',reviewCount]].map(([review,label,count])=>
          <button key={label} aria-pressed={reviewOnly===review} onClick={()=>updateView({list:review?'review':'all'})}>{label} <span>{count}</span></button>)}</div>
        <div className="ledger-scroll"><table><thead><tr><th scope="col">Product</th><th scope="col">Listing</th><th scope="col">Sold</th><th scope="col">At close</th><th scope="col">Ordered</th></tr></thead>
        <tbody>{rows.map(row=><tr key={row.id}><th scope="row"><a ref={row.id===focusSku ? returnProduct : undefined} href={sellerLink('/inventory/replay',shop,{date:day.date,sku:row.id})}>{row.name}</a><small>SKU {row.id}</small></th>
          <td><span className={needsReview(row)?'stock-status attention':'stock-status'}>{row.paused?'Paused':row.remaining?'In stock':'Sold out'}</span></td><td>{row.sold}</td><td><b>{row.remaining}</b></td><td>{row.order}</td></tr>)}</tbody></table></div>
        {!rows.length && <div className="ledger-empty"><strong>All listings are in stock.</strong><span>No paused or sold-out listings on {dateLabel(day.date)}.</span></div>}
      </section>
      <div className="daily-activity">
        <section className="work-panel sales-panel"><div className="section-heading"><h2>Sales activity</h2>
          <div role="group" aria-label="Sales period" className="dash-toggle">{[7,14].map(value=><button key={value} aria-pressed={period===value} onClick={()=>updateView({period:value})}>{value} days</button>)}</div></div>
          <p><b>{dailySales.reduce((sum,value)=>sum+value,0)} units sold</b> · {dateLabel(windowDays[0].date)} – {dateLabel(windowDays.at(-1).date)}</p>
          <div className="sales-bars" role="group" aria-label="Select a trading day">{windowDays.map((entry,i)=>
            <button key={entry.date} aria-label={dateLabel(entry.date)+', '+dailySales[i]+' units sold'} aria-pressed={entry.date===day.date}
              onClick={()=>updateView({date:entry.date,end:days[end].date})}><span>{dailySales[i]}</span><i style={{height:Math.max(2,65*dailySales[i]/peak)+'px'}}/></button>)}</div>
          <div className="dash-axis"><span>{dateLabel(windowDays[0].date)}</span><span>{dateLabel(windowDays.at(-1).date)}</span></div>
        </section>
        <RecentMovements days={days} index={index} seller={seller} shop={shop}/>
      </div>
      <div className="dash-footer"><span>Simulated shop data · {policies.usual.label} · Seed 1</span><a href={sellerLink('/model/sandbox',shop)}>Compare policies <Icon name="arrow"/></a></div>
    </>}
  </main>;
}

export function Catalog({query}) {
  const term = query.trim().toLowerCase();
  const groups = sellers.map((s,i)=>{
    const shopMatches = [s.name,s.place,s.category].some(v=>v.toLowerCase().includes(term));
    const items = s.items.map((name,j)=>({name,id:s.fixture.skus[j].id}))
      .filter(item=>shopMatches || item.name.toLowerCase().includes(term) || ('sku '+item.id).toLowerCase()===term);
    return {seller:s,index:i,items};
  }).filter(g=>g.items.length);
  const count = groups.reduce((sum,g)=>sum+g.items.length,0);
  return <main className="market-home market-catalog">
    <h1>{query ? 'Search results' : 'Shop directory'}</h1><a href="#/">Seller Centre</a>
    <p>{count} {count===1?'product':'products'}{query && <> matching “{query}”</>}</p>
    {groups.map(({seller,index,items})=><section key={seller.name}><div className="catalog-shop">
      <img src={'/catalog/'+art[index]+'.webp'} alt="" width="76" height="76"/>
      <div><h2>{seller.name}</h2><span>{seller.category} · {seller.place}</span></div></div>
      <ul>{items.map(item=><li key={item.id}><a href={sellerLink('/inventory/replay',index,{sku:item.id})}><span>{item.name} <small>SKU {item.id}</small></span><Icon name="arrow"/></a></li>)}</ul></section>)}
    {!count && <a className="market-cta" href="#/search">Browse all products <Icon name="arrow"/></a>}
  </main>;
}
