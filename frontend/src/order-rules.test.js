import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {normalize,orderDecision} from './settings.js';
import {makeWorld,policies,simulate} from './simulation.js';

test('minimums respect hard limits and never create an unsolicited order',()=>{
  const settings=normalize({maxUnits:30});
  const limits={minimum:15,cap:40,remaining:20,paused:false};
  for(const [proposal,expected] of [[0,0],[2,15],[18,18],[50,20]])
    assert.equal(orderDecision(proposal,settings,limits).quantity,expected);
  for(const override of [{remaining:14},{cap:12},{paused:true}])
    assert.equal(orderDecision(20,settings,{...limits,...override}).quantity,0);
  assert.equal(orderDecision(20,{...settings,ordersEnabled:false},limits).quantity,0);
});

for(const id of ['S1-clean-steady','S3-campaign-transfer','S5-regime-break']){
  test(id+' enforces seller minimums and daily allocation for every policy',async()=>{
    const fixture=JSON.parse(readFileSync(new URL('../../scenarios/'+id+'.json',import.meta.url)));
    const settings=normalize({minimums:{[id]:{A:18,B:12,C:9}},dailyLimit:35});
    for(const policy of Object.values(policies)){
      const days=await simulate(fixture,makeWorld(fixture),policy,undefined,settings);
      assert.ok(days.at(-1).ordered>0);
      for(const day of days){
        assert.ok(day.rows.reduce((n,r)=>n+r.order,0)<=35);
        assert.ok(day.sold<=day.demand);
        for(const r of day.rows){
          assert.ok(r.order===0 || r.order>=settings.minimums[id][r.id]);
          assert.ok(r.order<=fixture.seller.supplier_cap[r.id]);
        }
      }
    }
  });
}
