import {reportUrl} from "./reportMode.js";
import React, { useEffect, useState } from "react";

function Evidence({ title, records }) {
  return <section className="replay-evidence">
    <h3>{title}</h3>
    {records.length === 0 ? <p>None</p> : <ul>
      {records.map(record => <li key={JSON.stringify([record.id, record.version])}>
        <code>{record.id} · v{record.version}</code>
        <p>{record.claim}</p>
      </li>)}
    </ul>}
  </section>;
}

function DecisionCard({ name, decision }) {
  return <section className="replay-card" aria-label={name + " decision"}>
    <header><h2>{name} arm</h2>
      {decision ? <p className="replay-qty"><strong>{decision.orderQty}</strong> units to order</p>
        : <p>Decision unavailable</p>}
    </header>
    {decision && <>
      <Evidence title="Available to the agent" records={decision.available_records} />
      <Evidence title="Cited for this decision" records={decision.cited_records} />
    </>}
  </section>;
}

export function ReplayDecisions({ group }) {
  return <>
    {group.errors.length > 0 && <div role="alert"><strong>Integration error</strong>
      {group.errors.map(message => <p key={message}>{message}</p>)}</div>}
    <div className="replay-pair">
      <DecisionCard name="Control" decision={group.decisions.control} />
      <DecisionCard name="Context" decision={group.decisions.context} />
    </div>
  </>;
}

export default function CampaignReplay({children}) {
  const [bundle, setBundle] = useState(null);
  const [error, setError] = useState("");
  const [seed, setSeed] = useState(1);

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        const response = await fetch(reportUrl("replay"), { signal: controller.signal });
        if (!response.ok) {
          const detail = await response.json().catch(() => ({}));
          throw new Error(detail.detail || "Could not load the saved replay.");
        }
        setBundle(await response.json());
      } catch (err) {
        if (!controller.signal.aborted) setError(err.message);
      }
    }
    load();
    return () => controller.abort();
  }, []);

  const group = bundle?.seeds[seed];
  return <main className="evaluation campaign-replay">
    <header className="score-header"><div>
      <h1>Campaign decision replay</h1>
      <p>S3 · SKU C · 2 December 2026</p>
    </div>
    {bundle && <div className="score-actions">
      <label>Seed <select value={seed} onChange={event => setSeed(Number(event.target.value))}>
        {Object.keys(bundle.seeds).map(value => <option key={value} value={value}>{value}</option>)}
      </select></label>
      <button type="button" onClick={() => setSeed(1)}>Reset</button>
    </div>}</header>
    {children}
    {error && <p role="alert">{error}</p>}
    {!error && !bundle && <p role="status">Loading saved decisions…</p>}
    {bundle && <>
      <p className="replay-source">{bundle.source === "fixture"
        ? "Sample fixture · Illustrative orders and evidence for testing the replay."
        : "Saved run · Orders and evidence captured at decision time."}</p>
      <ReplayDecisions group={group} />
    </>}
  </main>;
}
