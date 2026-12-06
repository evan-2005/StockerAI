import React, {useEffect, useRef, useState} from 'react';
import {defaultTerms, extendPattern, savePattern, simulatePattern, skuDefaults} from './DemandPatternPicker';

const fields = [
  ['minimum_order','Minimum order (units)',1,1],
  ['opening_cash','Opening cash (RM)',0,0.01],
  ['capacity','Warehouse space (slots)',0,1],
  ['unit_cost','Purchase cost (RM/unit)',0.01,0.01],
  ['space_per_unit','Slots per unit',1,1],
];

export default function RestockSettings({pattern, onApply, onPause}) {
  const terms = pattern.week.terms ?? defaultTerms;
  const [draft,setDraft] = useState(terms);
  const [profiles,setProfiles] = useState({});
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState('');
  const dropdown = useRef(null);
  const request = useRef(null);
  useEffect(() => () => request.current?.abort(), []);

  function profile() {
    return {unit_cost:draft.unit_cost,space_per_unit:draft.space_per_unit};
  }
  function selectSku(sku) {
    const updated = {...profiles,[draft.sku]:profile()};
    setProfiles(updated);
    setDraft({...draft,sku,...updated[sku]});
  }
  async function apply(event) {
    event.preventDefault();
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setError('');
    try {
      const configured = {sku:draft.sku,...Object.fromEntries(fields.map(([k]) => [k,Number(draft[k])]))};
      const week = await simulatePattern(extendPattern(pattern.week.judgeDemand), controller.signal, configured);
      if (controller.signal.aborted) return;
      const result = {...pattern,week,skuProfiles:{...profiles,[draft.sku]:profile()}};
      savePattern(result);
      onApply(result);
      dropdown.current.open = false;
    } catch (err) {
      if (!controller.signal.aborted) setError(err.message);
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }
  return <details ref={dropdown} className="restock-settings" onToggle={e => {
    if (!e.currentTarget.open) return;
    onPause();
    setDraft(terms);
    setProfiles({...skuDefaults,...pattern.skuProfiles});
    setError('');
  }}>
    <summary>Restock settings</summary>
    <form onSubmit={apply}><fieldset disabled={busy}>
      <label>SKU<select value={draft.sku} onChange={e => selectSku(e.target.value)}>
        {Object.keys(profiles).map(sku => <option key={sku}>{sku}</option>)}
      </select></label>
      {fields.map(([key,label,min,step]) => <label key={key}>{label}<input type="number" min={min}
        step={step} required value={draft[key]} onChange={e => setDraft({...draft,[key]:e.target.value})}/></label>)}
      <p>Sales pay out the next morning. Each restock costs RM3 plus the purchase price.</p>
      <button className="primary">{busy ? 'Running…' : 'Apply to both policies'}</button>
    </fieldset>{error && <p role="alert">{error}</p>}</form>
  </details>;
}
