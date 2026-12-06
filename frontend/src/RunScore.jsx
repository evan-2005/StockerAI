import React, { useEffect, useRef, useState } from "react";
import {reportUrl, staticReports} from "./reportMode.js";
import {SavedOrderExport} from './OrderExport';
import {offlineScore} from './offlineScore.js';

const money = new Intl.NumberFormat("en-MY", { style: "currency", currency: "MYR" });
const rate = new Intl.NumberFormat("en-MY", { style: "percent", maximumFractionDigits: 3 });

export default function RunScore({children}) {
  const [score, setScore] = useState(null);
  const [error, setError] = useState("");
  const [source,setSource] = useState("example-fixture");
  const [busy, setBusy] = useState(true);
  const input = useRef(null);

  async function load(file) {
    setBusy(true);
    setSource(file ? "uploaded-run" : "example-fixture");
    setError("");
    try {
      let response;
      if (file) {
        const body = await file.text();
        const saved = JSON.parse(body);
        if (staticReports) {
          setScore(offlineScore(saved));
          return;
        }
        response = await fetch("/api/evaluation/score", {
          method: "POST", headers: { "Content-Type": "application/json" }, body,
        });
      } else {
        response = await fetch(reportUrl("example"));
      }
      if (!response.ok) {
        const { detail } = await response.json();
        const message = Array.isArray(detail)
          ? detail.map((item) => item.loc.slice(1).join(".") + ": " + item.msg).join("; ")
          : detail;
        throw new Error(message || "Could not score the saved run.");
      }
      setScore(await response.json());
    } catch (err) {
      setScore(null);
      setError(err instanceof SyntaxError ? "The file must contain valid JSON." : err.message);
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => { load(); }, []);
  const metrics = score && [
    ["Order cost", money.format(score.order_cost)],
    ["Holding cost", money.format(score.holding_cost)],
    ["Lost margin", money.format(score.lost_margin)],
    ["Listing downtime", score.downtime_minutes == null ? "Unavailable" :
      (score.downtime_minutes / 60).toLocaleString("en-MY", { maximumFractionDigits: 2 }) + " SKU-h"],
  ];
  return <main className="evaluation">
    <header className="score-header"><div>
      <h1>Single-run evaluation</h1>
      {score && <p>{score.scenario_id === "test-6" ? "Test 6 · Hand-calculated fixture" : score.scenario_id} · {score.arm} arm · Seed {score.seed}</p>}
    </div><div className="score-actions">
      <button disabled={busy} onClick={() => input.current.click()}>Open saved run</button>
      <input ref={input} type="file" accept=".json,application/json" hidden onChange={(event) => {
        const file = event.target.files[0];
        event.target.value = "";
        if (file) load(file);
      }} />
      {!busy && score && <SavedOrderExport score={score} source={source}/>}
      <button disabled={busy} onClick={() => load()}>Load example</button>
    </div></header>
    {children}
    {busy && <p role="status">Scoring saved outcomes…</p>}
    {error && <p role="alert">{error}</p>}
    {score && !busy && <>
      <section className="score-summary" aria-label="Run result">
        <div><h2>{score.partial_costs ? "Cost on recorded days" : "Total cost"}</h2><strong>{money.format(score.total_cost)}</strong></div>
        <div><h2>Eligibility</h2><b>{score.status}</b></div>
        <div><h2>Peak seven-day penalty</h2><b>{score.peak ? score.peak.points + " points" : "N/A"}</b>
          {score.peak && <p>First reached {score.peak.ending}</p>}</div>
      </section>
      {score.missing_dates.length > 0 && <details><summary>Daily counts unavailable on {score.missing_dates.length} {score.missing_dates.length === 1 ? 'date' : 'dates'}</summary>
        <p>{score.missing_dates.join(', ')}</p><p>The CSV leaves unrecorded counts blank.</p></details>}
      <dl className="score-metrics">{metrics.map(([name, value]) =>
        <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>
      <section aria-labelledby="window-title"><h2 id="window-title">Seven-day windows</h2>
        <p>{score.start} to {score.end} · NFR is the share of orders that were non-fulfilled.</p>
        <div className="window-scroll"><table><thead><tr>
          {["Window ending", "Orders", "Non-fulfilled", "NFR", "Points", "Status"].map(x => <th key={x} scope="col">{x}</th>)}
        </tr></thead><tbody>{score.windows.map(w => <tr key={w.ending} data-status={w.status}>
          <th scope="row">{w.ending}</th><td>{w.orders ?? "—"}</td><td>{w.non_fulfilled ?? "—"}</td>
          <td>{w.nfr === null ? "—" : rate.format(w.nfr)}</td><td>{w.points ?? "—"}</td><td>{w.status}</td>
        </tr>)}</tbody></table></div>
      </section>
    </>}
  </main>;
}
