import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {simulate} from './simulation.js';

test('chart rows retain demand and physical stock during closures without exposing them to the policy', async () => {
  const fixture = JSON.parse(readFileSync(new URL('../../scenarios/S1-clean-steady.json',import.meta.url)));
  const observations = [];
  const policy = {create: () => ({decide(observation) { observations.push(observation); return 0; }})};
  const world = [true,false].map((paused,i) => ({
    date: '2026-06-0'+(i+1), items: fixture.skus.map(sku => ({paused,demand:sku.initial_stock+5}))
  }));
  const [closed,open] = await simulate(fixture,world,policy);
  fixture.skus.forEach((sku,i) => {
    assert.equal(closed.rows[i].demand,sku.initial_stock+5);
    assert.equal(closed.rows[i].sold,0);
    assert.equal(closed.rows[i].closingStock,sku.initial_stock);
    assert.equal(observations[i].stock,0);
    assert.equal(open.rows[i].closingStock,0);
    assert.equal(open.rows[i].demand-open.rows[i].sold,5);
  });
  for (const observation of observations) {
    assert.ok(!('demand' in observation || 'closingStock' in observation));
    assert.ok(observation.history.every(row => !('demand' in row || 'closingStock' in row)));
  }
});
