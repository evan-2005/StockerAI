import assert from 'node:assert/strict';
import test from 'node:test';
import sample from '../../backend/fixtures/test-6.json' with { type: 'json' };
import {offlineScore} from './offlineScore.js';

test('saved fixture reproduces the published score', () => {
  const score = offlineScore(sample);
  assert.deepEqual([score.order_cost,score.holding_cost,score.lost_margin,score.total_cost],[20,2,40,62]);
  assert.deepEqual(score.peak,{points:1,ending:'2026-06-07'});
  assert.equal(score.downtime_minutes,120);
  assert.equal(score.status,'Breach');
  assert.deepEqual(score.windows.slice(-2).map(w => w.nfr),[0.1,0]);
});

test('uses the registered horizon and distinguishes absent, zero and incomplete observations', () => {
  const run = structuredClone(sample);
  run.scenario_id = 'S3-campaign-transfer';
  run.days.forEach(day => { day.total_orders = day.non_fulfilled_orders = 0; });
  delete run.days[7].total_orders;
  run.days[7].listing_downtime_minutes = null;
  const score = offlineScore(run);
  assert.equal(score.end,'2026-12-04');
  assert.equal(score.status,'Incomplete');
  assert.equal(score.downtime_minutes,null);
  assert.equal(score.windows[6].status,'N/A — no orders');
  assert.equal(score.windows[7].status,'Incomplete');
  assert.equal(score.peak,null);
  assert.equal(score.partial_costs,true);
});

test('missing final day keeps the earlier breach and leaves total downtime unknown', () => {
  const run = structuredClone(sample);
  run.days.pop();
  const score = offlineScore(run);
  assert.equal(score.status,'Incomplete');
  assert.equal(score.downtime_minutes,null);
  assert.equal(score.known_breach,true);
  assert.equal(score.peak.ending,'2026-06-07');
});

test('rejects invalid counts, SKU keys and duplicate dates', () => {
  for (const override of [{restock_orders:-1},{closing_stock_units:2.5},{total_orders:0},
    {listing_downtime_minutes:undefined},{lost_units_by_sku:{X:1}},{date:'2026-06-02'}]) {
    const run = structuredClone(sample);
    Object.assign(run.days[0],override);
    assert.throws(() => offlineScore(run));
  }
});
