import {SavedOrderExport} from './OrderExport';
import {reportUrl} from "./reportMode.js";
import React, { useEffect, useState } from "react";
import { ReplayDecisions } from "./CampaignReplay.jsx";

const opening = "S3-campaign-transfer";
const arms = ["control", "context", "deterministic", "oracle"];
const outcomes = ["Context win", "Control win", "Tie", "Breach", "Incomplete"];
const names = {
  "S1-clean-steady": "S1 · Clean steady",
  [opening]: "S3 · Campaign transfer",
  "S5-regime-break": "S5 · Regime break",
};
const money = new Intl.NumberFormat("en-MY", {style: "currency", currency: "MYR"});
const percent = new Intl.NumberFormat("en-MY", {style: "percent", maximumFractionDigits: 1});

export default function Comparison({children}) {
  const [dataset, setDataset] = useState("default");
  const datasetPicker = <label>Saved dataset
    <select value={dataset} onChange={event => setDataset(event.target.value)}>
      <option value="default">Default comparison</option>
      <option value="buyer-orders-live">ILMU GLM 5.3 Flash · S3 seeds 1–5 · Next-day delivery</option>
      <option value="buyer-orders-offline">Offline model · 3 scenarios × 5 seeds · Next-day delivery</option>
      <option value="registered">Measured baselines · Registered delivery</option>
      <option value="next-day">Measured baselines · Next-day delivery</option>
    </select></label>;
  return <DatasetReport key={dataset} dataset={dataset} picker={datasetPicker}>{children}</DatasetReport>;
}

function DatasetReport({dataset, picker, children}) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [exportArm,setExportArm] = useState("deterministic");
  const [scenario, setScenario] = useState(opening);
  const [seed, setSeed] = useState(1);
  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        const response = await fetch(reportUrl("comparison", dataset), {signal: controller.signal});
        if (!response.ok) throw new Error("The saved comparison could not be loaded.");
        setData(await response.json());
      } catch (err) {
        if (!controller.signal.aborted) setError(err.message);
      }
    }
    load();
    return () => controller.abort();
  }, [dataset]);
  if (!data) return <main className="evaluation"><h1>Stock decision comparison</h1>
    {children}{picker}
    <p role={error ? "alert" : "status"}>{error || "Calculating the comparison…"}</p></main>;

  const report = data.scenarios.find(item => item.id === scenario);
  const row = report.seeds.find(item => item.seed === seed);
  const availableArms = arms.filter(arm => row.arms[arm].daily_orders);
  const selectedArm = availableArms.includes(exportArm) ? exportArm : availableArms[0];
  return <main className="evaluation campaign-replay comparison">
    <header className="score-header"><div><h1>Stock decision comparison</h1>
      <p>{data.source === "fixture" ? "Test fixture · Synthetic outcomes for checking the scorer." : "Saved simulation outcomes"}
        {" · "}{data.delivery_timing === "next-day" ? "Next-day delivery for all SKUs" : "Registered delivery (5/7/10 days)"}
        {" · Base scenario "}<code>{data.scenario_revision.slice(0, 7)}</code></p></div>
      <div className="score-actions">{picker}<label>Scenario
      <select id="comparison-scenario" value={scenario} onChange={e => setScenario(e.target.value)}>
        {data.scenarios.map(item => <option key={item.id} value={item.id}>{names[item.id]}</option>)}
      </select></label><button onClick={() => { setScenario(opening); setSeed(1); }}>Reset</button></div>
    </header>
    {children}
    <section className="score-summary" aria-label="Scenario result">
      <div><h2>Gap closed</h2><strong>{report.gap_closed === null ? "N/A" : percent.format(report.gap_closed)}</strong></div>
      <div><h2>Eligible seeds</h2><b>{report.eligible_seeds} of {report.seeds.length}</b></div>
    </section>
    <dl className="score-metrics">{outcomes.map(outcome =>
      <div key={outcome}><dt>{outcome}</dt><dd>{report.outcomes[outcome] ?? 0}</dd></div>)}</dl>
    <h2>Cost by arm</h2>
    <div className="window-scroll"><table><thead><tr>
      {["Seed", ...arms, "Paired outcome"].map(item => <th scope="col" key={item}>{item}</th>)}
    </tr></thead><tbody>{report.seeds.map(item => <tr key={item.seed}>
      <th scope="row">{item.seed}</th>
      {arms.map(arm => <td key={arm}>{item.arms[arm].total_cost === null ? "—" : money.format(item.arms[arm].total_cost)}
        <small>{item.arms[arm].status}
          {item.arms[arm].status === "Incomplete" && item.arms[arm].known_breach && " · seven-day NFR breach"}
          {item.arms[arm].partial_costs ? " · partial cost" : ""}</small></td>)}
      <td>{item.outcome}{item.affected.length > 0 && <small>{item.affected.join(", ")}</small>}</td>
    </tr>)}</tbody></table></div>
    <div className="score-header selection"><h2>{scenario === opening ? "2 December reorder · SKU C" : "Run details"}</h2>
      <div className="score-actions"><label htmlFor="comparison-seed">Inspect seed</label>
      <select id="comparison-seed" value={seed} onChange={e => setSeed(Number(e.target.value))}>
        {report.seeds.map(item => <option key={item.seed} value={item.seed}>{item.seed}</option>)}
      </select>{selectedArm && <><label htmlFor="export-arm">Export arm</label>
      <select id="export-arm" value={selectedArm} onChange={e=>setExportArm(e.target.value)}>
        {availableArms.map(arm=><option key={arm}>{arm}</option>)}</select>
      <SavedOrderExport score={row.arms[selectedArm]} source={data.source+'-'+data.delivery_timing}/></>}</div></div>
    {arms.map(arm => {
      const score = row.arms[arm];
      if (!score.issues.length && !score.missing_dates.length) return null;
      return <div key={arm}>
        {score.issues.length > 0 && <p role="status">{arm} · {score.issues.join(" ")}</p>}
        {score.missing_dates.length > 0 && <details>
          <summary>{arm} · Dates missing daily fulfilment counts ({score.missing_dates.length})</summary>
          <p>{score.missing_dates.join(", ")}</p>
        </details>}
      </div>;
    })}
    {scenario === opening && <>
      <ReplayDecisions group={data.replay.seeds[seed]} />
      <dl className="score-metrics">{["deterministic", "oracle"].map(arm => {
        const entry = data.replay.seeds[seed].decisions[arm];
        return <div key={arm}><dt>{arm} order</dt><dd>{entry ? entry.orderQty + " units" : "Unavailable"}</dd></div>;
      })}</dl>
    </>}
    <details><summary>Score breakdown for seed {seed}</summary><div className="window-scroll">
      <table><thead><tr>{["Arm", "Order cost", "Holding cost", "Lost margin", "Downtime (SKU-h)", "Peak penalty"].map(k =>
        <th key={k}>{k}</th>)}</tr></thead><tbody>{arms.map(arm => {
        const score = row.arms[arm];
        return <tr key={arm}><th scope="row">{arm}</th>
          {["order_cost", "holding_cost", "lost_margin"].map(key =>
            <td key={key}>{score[key] == null ? "—" : money.format(score[key])}</td>)}
          <td>{score.downtime_minutes == null ? "—" : (score.downtime_minutes / 60).toFixed(1)}</td>
          <td>{score.peak ? score.peak.points + " · " + score.peak.ending : "N/A"}</td></tr>;
      })}</tbody></table></div></details>
  </main>;
}
