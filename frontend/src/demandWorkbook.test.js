import assert from 'node:assert/strict';
import {fileURLToPath} from 'node:url';
import test from 'node:test';
import {readSheet} from 'read-excel-file/node';
import {demandFromRows} from './demandWorkbook.js';

test('the downloadable workbook imports its full 30-day spike scenario', async () => {
  const path = fileURLToPath(new URL('../public/demand-template.xlsx', import.meta.url));
  const buyers = demandFromRows(await readSheet(path), 30);
  assert.deepEqual(buyers, Array.from({length:30}, (_, i) => i === 11 || i === 12 ? 75 : 20));
});

test('matches reordered columns and days, including an explicit zero', () => {
  assert.deepEqual(demandFromRows([['Demand', ' DAY '], ['12', 2], [], [0, 1]], 2), [0, 12]);
});

test('identifies missing, duplicate and out-of-range days', () => {
  const headers = ['Day', 'Demand'];
  assert.throws(() => demandFromRows([['Day', 'Units']], 2), /Day and Demand columns/);
  assert.throws(() => demandFromRows([headers, [2, 10]], 2), /Day 1 is missing/);
  assert.throws(() => demandFromRows([headers, [2, 0], [2, 3]], 2), /Day 2 appears twice/);
  assert.throws(() => demandFromRows([headers, [3, 10]], 2), /day from 1 to 2/);
});

test('requires an explicit whole buyer count within the simulation range', () => {
  for (const value of [null, '', ' ', true, 'ten', 0.1, -1, 2147483648]) {
    assert.throws(() => demandFromRows([['Day', 'Demand'], [1, value]], 1), /whole demand count.*day 1/);
  }
});
