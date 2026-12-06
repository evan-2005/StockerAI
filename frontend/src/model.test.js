import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createServer} from 'node:http';
import test from 'node:test';
import {modelUrl, remotePolicy} from './model.js';
import {normalize} from './settings.js';
import {makeWorld, simulate} from './simulation.js';

const fixture = JSON.parse(readFileSync(new URL('../../scenarios/S1-clean-steady.json', import.meta.url)));

async function serve(t, handler) {
  const server = createServer(handler);
  await new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(0, '127.0.0.1', resolve);
  });
  t.after(() => new Promise(resolve => {
    server.close(resolve);
    server.closeAllConnections();
  }));
  return 'http://127.0.0.1:' + server.address().port;
}

test('remote model proposals pass through sizing, MOQ and daily capacity in a real replay', async t => {
  const requests = [];
  const endpoint = await serve(t, async (req, res) => {
    let body = '';
    for await (const chunk of req) body += chunk;
    requests.push({method:req.method, type:req.headers['content-type'], ...JSON.parse(body)});
    res.setHeader('Content-Type', 'application/json');
    res.end(JSON.stringify({orderQty:4}));
  });
  const settings = normalize({level:'Assertive',dailyLimit:12,minimums:{[fixture.id]:{A:8}}});
  const policy = remotePolicy(endpoint, new AbortController().signal, settings);
  const world = makeWorld(fixture, 1).slice(0, 2);
  const days = await simulate(fixture, world, policy, undefined, settings);
  assert.deepEqual(days.map(d => d.rows.map(r => r.order)), [[8,4,0],[8,4,0]]);
  assert.deepEqual(days[0].rows.map(r => [r.proposed,r.requested]), [[4,5],[4,5],[4,5]]);
  assert.equal(requests.length, 6);
  assert.equal(new Set(requests.map(r => r.runId)).size, 1);
  for (const request of requests) {
    assert.equal(request.method, 'POST');
    assert.equal(request.type, 'application/json');
    assert.equal('demand' in request.observation, false);
    assert.equal('seed' in request.observation, false);
  }
  assert.deepEqual(requests.slice(0,3).map(r => r.observation.orderLimits.remaining), [12,4,0]);
  assert.equal(requests[3].observation.history.length, 2);
  await simulate(fixture, world.slice(0,1), policy, undefined, settings);
  assert.notEqual(requests[6].runId, requests[0].runId);
});

test('model errors remain distinguishable from zero-unit proposals', async t => {
  const endpoint = await serve(t, (req, res) => {
    if (req.url === '/unavailable') res.writeHead(503).end();
    else if (req.url === '/html') res.end('<html></html>');
    else res.end('null');
  });
  for (const [path, message] of [['/unavailable', /HTTP 503/], ['/html', /invalid JSON/], ['/null', /nonnegative integer/]]) {
    const policy = remotePolicy(endpoint + path, new AbortController().signal);
    await assert.rejects(policy.create().decide({}), message);
  }
});

test('stopping inference rejects an outstanding request', async t => {
  const control = new AbortController();
  let started;
  const received = new Promise(resolve => { started = resolve; });
  const endpoint = await serve(t, () => started());
  const decision = remotePolicy(endpoint, control.signal).create().decide({});
  await received;
  control.abort();
  await assert.rejects(decision, {name:'AbortError'});
});

test('optional model configuration accepts a same-origin route or HTTPS service', () => {
  const local = 'http://localhost:5173';
  assert.equal(modelUrl('', local), '');
  assert.equal(modelUrl('/api/decide', local), local+'/api/decide');
  assert.equal(modelUrl('https://model.example/decide', local), 'https://model.example/decide');
  assert.throws(() => modelUrl('http://model.example/decide', local), /HTTPS/);
});
