import assert from 'node:assert/strict';
import test from 'node:test';
import fixture from '../../backend/fixtures/test-6.json' with {type:'json'};
import {offlineScore} from './offlineScore.js';
import {dailyOrderCsv,replayOrderRows,savedOrderRows} from './dailyOrders.js';

test('exports chronological daily customer orders with explicit gaps, partial counts and zeros',()=>{
  const run = structuredClone(fixture);
  run.days.shift();
  run.days[0].total_orders = null;
  run.days[1].total_orders = 0;
  run.days.reverse();
  const rows = savedOrderRows(offlineScore(run));
  const csv = dailyOrderCsv(rows,{scenario:run.scenario_id,seed:run.seed,source:'uploaded-run'});
  assert.equal(rows.length,8);
  assert.match(csv,/2026-06-01,test-6,1,context,uploaded-run,,,unavailable,,\r\n/);
  assert.match(csv,/2026-06-02,test-6,1,context,uploaded-run,,0,partial,,\r\n/);
  assert.match(csv,/2026-06-03,test-6,1,context,uploaded-run,0,0,recorded,,\r\n/);
  assert.match(csv,/2026-06-08,test-6,1,context,uploaded-run,2,0,recorded,,\r\n/);
});

test('unit-based replay exports daily deltas for each arm and leaves order counts unavailable',()=>{
  const baseline = [{date:'2026-06-01',demand:10,sold:8},{date:'2026-06-02',demand:15,sold:11}];
  const rows = replayOrderRows({baseline,model:[{...baseline[0],sold:6}]});
  const csv = dailyOrderCsv(rows,{scenario:'S1-clean-steady',seed:1,source:'simulated-units'});
  assert.equal(rows.length,3);
  assert.match(csv,/baseline,simulated-units,,,unavailable,3,2\r\n/);
  assert.match(csv,/model,simulated-units,,,unavailable,6,4\r\n/);
});
