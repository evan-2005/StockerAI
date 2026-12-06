import React, {useEffect, useRef, useState} from 'react';
import presets from './supplierWeek.json';
import {readDemandWorkbook} from './demandWorkbook';

const storageKey = 'stocker.demand-patterns.v1';
export const comparisonDays = presets[0].week.judgeDemand.length;
export const selloutGrowthPercent = presets[0].week.selloutGrowthPercent;
export const defaultTerms = presets[0].week.terms;
export const skuDefaults = presets[0].week.skuDefaults;

export function extendPattern(buyers) {
  return Array.from({length:comparisonDays}, (_,i) => buyers[i % buyers.length]);
}

function savedPatterns() {
  let saved;
  try { saved = JSON.parse(localStorage.getItem(storageKey)); } catch { saved = []; }
  return Array.isArray(saved) ? saved : [];
}

export function demandPatterns() {
  return [...new Map([...presets,...savedPatterns()].map(p => [p.id,p])).values()];
}

export async function simulatePattern(buyers, signal, terms = defaultTerms) {
  const response = await fetch('/api/simulation/week', {method:'POST',signal,
    headers:{'Content-Type':'application/json'}, body:JSON.stringify({buyers,terms})});
  if (!response.ok || !response.headers.get('content-type')?.includes('application/json')) {
    throw new Error('The simulator could not run this pattern. Check the local backend and try again.');
  }
  return response.json();
}

export function savePattern(pattern) {
  const saved = savedPatterns().filter(p => p.id !== pattern.id);
  localStorage.setItem(storageKey,JSON.stringify([...saved,pattern]));
}

export default function DemandPatternPicker({pattern, patterns, onSelect, onPause}) {
  const [editing,setEditing] = useState(false);
  const [name,setName] = useState('');
  const [buyers,setBuyers] = useState([]);
  const [busy,setBusy] = useState('');
  const [error,setError] = useState('');
  const [imported,setImported] = useState('');
  const fileInput = useRef(null);
  const request = useRef(null);
  useEffect(() => () => request.current?.abort(), []);
  function start() {
    onPause();
    setName('');
    setBuyers(extendPattern(pattern.week.judgeDemand).map(String));
    setError('');
    setImported('');
    setEditing(true);
  }

  async function importFile(event) {
    const file = event.target.files[0];
    event.target.value = '';
    if (!file) return;
    setBusy('import');
    setError('');
    setImported('');
    const controller = new AbortController();
    request.current = controller;
    try {
      const counts = await readDemandWorkbook(file, comparisonDays);
      if (controller.signal.aborted) return;
      setBuyers(counts.map(String));
      if (!name.trim()) setName(file.name.replace(/\.xlsx$/i, '').trim().slice(0, 80));
      setImported(`Imported ${counts.length} days from ${file.name}.`);
    } catch (reason) {
      if (!controller.signal.aborted) setError(reason.message);
    } finally {
      if (!controller.signal.aborted) setBusy('');
    }
  }

  async function save(event) {
    event.preventDefault();
    const title = name.trim();
    const used = () => demandPatterns().some(p => p.name.toLowerCase() === title.toLowerCase());
    if (!title || used()) {
      setError(title ? 'Choose a different pattern name.' : 'Enter a pattern name.');
      return;
    }
    setBusy('save');
    setError('');
    const controller = new AbortController();
    request.current = controller;
    try {
      const week = await simulatePattern(buyers.map(Number), controller.signal, pattern.week.terms);
      if (controller.signal.aborted) return;
      const created = {id:crypto.randomUUID(),name:title,week,skuProfiles:pattern.skuProfiles};
      if (used()) throw new Error('Choose a different pattern name.');
      try { savePattern(created); }
      catch { throw new Error('This browser could not save the pattern. Check its local storage and try again.'); }
      setEditing(false);
      onSelect(created.id);
    } catch (reason) {
      if (controller.signal.aborted) return;
      setError(reason instanceof TypeError ? 'The simulator is unreachable. Check the local backend and try again.' : reason.message);
    } finally {
      if (!controller.signal.aborted) setBusy('');
    }
  }

  return <div className="demand-pattern-picker">
    <div className="pattern-selection"><label>Demand pattern <select value={pattern.id} disabled={Boolean(busy)}
      onChange={event => {setEditing(false); onSelect(event.target.value);}}>
      {patterns.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
    </select></label>
      {!editing && <button type="button" className="pattern-new" onClick={start}>+ New pattern</button>}
    </div>
    {editing && <form className="pattern-editor" onSubmit={save}>
      <fieldset disabled={Boolean(busy)}><legend>New demand pattern</legend>
        <label>Pattern name <input required autoFocus maxLength={80} value={name} onChange={event => setName(event.target.value)}/></label>
        <div className="pattern-actions pattern-import">
          <input ref={fileInput} hidden type="file" accept=".xlsx" aria-label="Demand workbook" onChange={importFile}/>
          <button type="button" onClick={() => fileInput.current.click()}>Upload Excel</button>
          <a href={import.meta.env.BASE_URL + 'demand-template.xlsx'} download>Download Excel template</a>
          <span role="status">{busy === 'import' ? 'Reading workbook…' : imported}</span>
        </div>
        {error && <p role="alert">{error}</p>}
        <p>Buyer arrivals per day</p>
        <div className="pattern-days">{buyers.map((value,i) =>
          <label key={i}>{i + 1} Dec<input type="number" inputMode="numeric" required min="0" max="2147483647" step="1"
            value={value} onChange={event => setBuyers(buyers.map((v,j) => i === j ? event.target.value : v))}/></label>
        )}</div>
        <div className="pattern-actions"><button className="primary" type="submit">{busy === 'save' ? 'Running…' : 'Save and compare'}</button>
          <button type="button" onClick={() => setEditing(false)}>Cancel</button></div>
      </fieldset>
    </form>}
  </div>;
}
