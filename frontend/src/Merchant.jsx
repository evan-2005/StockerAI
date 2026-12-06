import React,{useRef,useState} from 'react';
import {defaults,factors,normalize,orderDecision} from './settings';
import {sellers} from './sellers';
import {sellerLink} from './sellerNavigation';

export default function Merchant({settings,onSave,shop,draft,setDraft}) {
  const [notice,setNotice]=useState('');
  const minimumFields=useRef(null);
  const seller=sellers[shop];
  const {fixture}=seller;
  const [previewSku,setPreviewSku]=useState('A'),[proposal,setProposal]=useState(20);
  const mins=draft.minimums[fixture.id] ?? {};
  const dirty=JSON.stringify(draft)!==JSON.stringify(settings);
  const defaultDraft=normalize({...defaults,name:draft.name});
  const canRestore=JSON.stringify(draft)!==JSON.stringify(defaultDraft);
  const preview=orderDecision(Number(proposal),draft,{minimum:mins[previewSku] ?? 1,
    cap:fixture.seller.supplier_cap[previewSku],remaining:draft.dailyLimit,paused:false},factors[draft.level]);
  const change = (key,value) => {setDraft({...draft,[key]:value});setNotice('');};
  function changeSeller(event) {
    const invalid=minimumFields.current.querySelector('input:invalid');
    if (invalid) {
      invalid.reportValidity();
      setNotice('Correct this seller’s supplier minimum before switching sellers.');
      return;
    }
    setNotice('');
    location.hash=sellerLink('/dashboard',event.target.value);
  }
  function save(event) {
    event.preventDefault();
    const invalidShop=sellers.findIndex(s=>Object.values(draft.minimums[s.fixture.id] || {}).some(value=>!Number.isInteger(value) || value<1 || value>999));
    if (invalidShop>=0) {
      setNotice('Enter a supplier minimum from 1 to 999 for '+sellers[invalidShop].name+'.');
      location.hash=sellerLink('/dashboard',invalidShop);
      minimumFields.current.scrollIntoView({block:'start'});
      return;
    }
    const next=normalize({...draft,maxUnits:Number(draft.maxUnits)});
    try {localStorage.setItem('stockerai.preferences',JSON.stringify(next));onSave(next);setDraft(next);setNotice('Settings saved on this device.');}
    catch {setNotice('This browser could not save your settings.');}
  }
  return <main className="merchant"><div className="page-title"><div><h1>Shop settings</h1><p>Order limits, supplier minimums and replenishment preferences.</p></div></div>
    <div className="merchant-layout"><form onSubmit={save}><section><label>Default shop<select aria-label="Default shop" value={draft.seller} onChange={e=>change('seller',Number(e.target.value))}>{sellers.map((s,i)=><option key={s.name} value={i}>{s.name}</option>)}</select></label></section>
    <section><h2>Order size</h2><p>Choose how much of each model-proposed order to send to the supplier.</p><fieldset aria-label="Order sizing">{Object.entries(factors).map(([level,factor])=><label className="radio-line" key={level}><input type="radio" name="level" checked={draft.level===level} onChange={()=>change('level',level)}/><b>{level}</b><span>{factor*100}% of proposal</span></label>)}</fieldset></section>
    <section><h2>Replenishment limits</h2>
    <label className="check-line"><input type="checkbox" checked={draft.ordersEnabled} onChange={e=>change('ordersEnabled',e.target.checked)}/>Enable replenishment orders</label>
    <label>Daily order limit across SKUs<input type="number" required min="0" max="999" value={draft.dailyLimit} onChange={e=>change('dailyLimit',e.target.value===''?'':Number(e.target.value))}/></label><small>The replay allocates this limit in SKU order each day.</small><label>Maximum units per SKU order<input type="number" required min="0" max="999" step="1" value={draft.maxUnits} onChange={e=>change('maxUnits',e.target.value)}/></label>
    <label className="check-line"><input type="checkbox" checked={draft.holdPaused} onChange={e=>change('holdPaused',e.target.checked)}/>Hold restocks while a listing is paused</label></section>
    <section ref={minimumFields}><h2>Supplier minimums</h2><p>Set the smallest order your supplier accepts. If a limit falls below the minimum, the order is held.</p>
    <label>Supplier shop<select aria-label="Supplier shop" value={shop} onChange={changeSeller}>{sellers.map((s,i)=><option key={s.name} value={i}>{s.name}</option>)}</select></label>
    {fixture.skus.map((sku,i)=><label key={sku.id}>{seller.items[i]} · SKU {sku.id} (supplier cap {fixture.seller.supplier_cap[sku.id]})
      <input type="number" required min="1" max="999" value={mins[sku.id] ?? 1} onChange={e=>change('minimums',{...draft.minimums,[fixture.id]:{...mins,[sku.id]:e.target.value===''?'':Number(e.target.value)}})}/></label>)}</section>
    <section><h2>Performance targets</h2><p>Compare these targets with observed results in the inventory simulator.</p>
    {[[ 'fillTarget','Minimum demand filled (%)'],['stockoutTarget','Maximum stockout SKU-days (%)']].map(([key,label])=><label key={key}>{label}<input type="number" required min="0" max="100" value={draft[key]} onChange={e=>change(key,e.target.value===''?'':Number(e.target.value))}/></label>)}</section>
    <div className="settings-save"><p role="status">{notice || (dirty?'Unsaved changes':'Preferences apply on this device')}</p><div className="settings-actions"><button type="submit" disabled={!dirty} className="primary">Save settings</button>{canRestore && <button type="button" onClick={()=>{setDraft(defaultDraft);setNotice('Default values selected.');}}>Restore defaults</button>}</div></div></form>
    <aside><h2>Order preview</h2><p>Active listing at the start of a trading day.</p><label>Preview SKU<select value={previewSku} onChange={e=>setPreviewSku(e.target.value)}>{fixture.skus.map((sku,i)=><option key={sku.id} value={sku.id}>{seller.items[i]}</option>)}</select></label>
    <label>Proposed units<input type="number" min="0" max="999" value={proposal} onChange={e=>setProposal(Math.min(999,Math.max(0,Math.floor(Number(e.target.value)))))}/></label>
    <dl><div><dt>Supplier minimum</dt><dd>{mins[previewSku] ?? 1}</dd></div><div><dt>Final order</dt><dd>{preview.quantity} units</dd></div></dl><p>{preview.reason}</p></aside></div></main>;
}
