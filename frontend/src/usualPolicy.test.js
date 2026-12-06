import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import {makeWorld, policies, simulate} from './simulation.js';

test('the usual estimate browser replay matches every saved registered deterministic order', async () => {
  const archive = readFileSync(new URL('../../runs/registered-baselines.json.gz', import.meta.url));
  const runs = JSON.parse(gunzipSync(archive)).runs.filter(row => row.arm === 'deterministic');
  assert.equal(runs.length, 15);
  for (const run of runs) {
    const fixture = JSON.parse(readFileSync(new URL('../../scenarios/'+run.scenario_id+'.json', import.meta.url)));
    const days = await simulate(fixture, makeWorld(fixture,run.seed), policies.usual);
    const orders = days.flatMap(day=>day.rows.map(row=>[day.date,row.id,row.order]));
    const recorded = run.decisions.map(row=>[row.date,row.sku,row.orderQty]);
    assert.deepEqual(orders, recorded, fixture.id+' seed '+run.seed);
    assert.deepEqual(days[0].rows.map(row=>row.question), ['lead_time','lead_time','lead_time']);
    assert.deepEqual(days[1].rows.map(row=>row.question), ['supplier_cap','supplier_cap','supplier_cap']);
  }
});
