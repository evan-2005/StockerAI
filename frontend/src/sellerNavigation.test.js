import test from 'node:test';
import assert from 'node:assert/strict';
import {sellerLink} from './sellerNavigation.js';

test('opening a supplier movement keeps its date separate from the dashboard selection',()=>{
  const overview='#/?shop=1&date=2026-11-11&end=2026-11-15&period=14&list=review';
  const movement=sellerLink('/inventory',1,{sku:'C',detailDate:'2026-11-09'},overview);
  assert.match(movement,/detailDate=2026-11-09/);
  assert.equal(sellerLink('/',1,{},movement),overview);
});

test('switching shops carries the review filters and drops the old selected product',()=>{
  const detail='#/inventory?shop=1&date=2026-11-11&sku=C&list=review';
  assert.equal(sellerLink('/model',2,{},detail),'#/model?shop=2&date=2026-11-11&list=review');
});
