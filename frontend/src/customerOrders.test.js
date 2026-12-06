import assert from 'node:assert/strict';
import test from 'node:test';
import fixture from '../../scenarios/S1-clean-steady.json' with {type:'json'};
import test6 from '../../backend/fixtures/test-6.json' with {type:'json'};
import {dailyOrderCsv, replayOrderRows} from './dailyOrders.js';
import {offlineScore} from './offlineScore.js';
import {simulate} from './simulation.js';

const hold = {create: () => ({decide: () => 0})};

function arrivals(buyers, paused = false) {
  return {demand: buyers.reduce((sum, buyer) => sum + buyer.units, 0), paused, buyers};
}

test('Test 6 from checkout through daily export and the seven-day scorer', async () => {
  const world = test6.days.map((day, i) => ({
    date: day.date,
    items: [
      arrivals(i === 0 ? [{units: 5}, {units: 50, staleListing: true}, {units: 50}] :
        Array.from({length: day.total_orders}, () => ({units: 1}))),
      arrivals([{units: 5, staleListing: true}], true),
      arrivals([])
    ]
  }));
  const days = await simulate(fixture, world, hold);
  const first = days[0].rows[0];
  assert.deepEqual(first.orders.map(o => [o.units,o.status]), [[5,'fulfilled'],[50,'seller_cancelled']]);
  assert.equal(first.sold,5);
  assert.equal(days[0].rows[1].orders.length,0);
  const ids = days.flatMap(d => d.rows.flatMap(row => row.orders.map(o => o.id)));
  assert.equal(new Set(ids).size,ids.length);
  const rows = replayOrderRows({context:days});
  for (const [i, row] of rows.entries()) {
    assert.equal(row.total_orders,test6.days[i].total_orders);
    assert.equal(row.non_fulfilled_orders,test6.days[i].non_fulfilled_orders);
  }
  assert.match(dailyOrderCsv(rows,{scenario:'test-6',seed:1,source:'simulator'}),
    /2026-06-01,test-6,1,context,simulator,2,1,recorded,5,105/);
  const score = offlineScore({...test6,days:test6.days.map((day,i) => ({...day,...rows[i]}))});
  assert.deepEqual(score.windows.slice(-2).map(w => [w.orders,w.non_fulfilled,w.status]),
    [[10,1,'Breach'],[10,0,'Within limit']]);
});

test('stockout blocks checkout and a known empty day exports recorded zeros', async () => {
  const days = await simulate(fixture,[{date:'2026-06-01',items:[
    arrivals([{units:40},{units:1}]),arrivals([]),arrivals([])
  ]},{date:'2026-06-02',items:fixture.skus.map(() => arrivals([]))}], hold);
  assert.deepEqual(days.map(d => [d.total_orders,d.non_fulfilled_orders]),[[1,0],[0,0]]);
});
