function wholeNumber(value) {
  if (typeof value === 'number') return value;
  return typeof value === 'string' && /^\d+$/.test(value.trim()) ? Number(value) : NaN;
}

export function demandFromRows(rows, days) {
  const headers = rows.map(row => row.map(cell => String(cell ?? '').trim().toLowerCase()));
  const header = headers.findIndex(row => row.includes('day') && row.includes('demand'));
  if (header < 0) throw new Error('The first sheet needs Day and Demand columns. Use the Excel template.');
  const dayColumn = headers[header].indexOf('day');
  const demandColumn = headers[header].indexOf('demand');
  const buyers = Array(days).fill(undefined);
  for (const row of rows.slice(header + 1)) {
    if (row.every(cell => cell == null || cell === '')) continue;
    const day = wholeNumber(row[dayColumn]);
    const demand = wholeNumber(row[demandColumn]);
    if (!Number.isInteger(day) || day < 1 || day > days) throw new Error(`Each row needs a day from 1 to ${days}.`);
    if (buyers[day - 1] !== undefined) throw new Error(`Day ${day} appears twice. Keep one row per day.`);
    if (!Number.isInteger(demand) || demand < 0 || demand > 2147483647) {
      throw new Error(`Enter a whole demand count from 0 to 2,147,483,647 for day ${day}.`);
    }
    buyers[day - 1] = demand;
  }
  const missing = buyers.indexOf(undefined);
  if (missing !== -1) throw new Error(`Day ${missing + 1} is missing. Include all ${days} days, using 0 for no demand.`);
  return buyers;
}

export async function readDemandWorkbook(file, days) {
  if (!/\.xlsx$/i.test(file.name)) throw new Error('Choose an Excel workbook (.xlsx).');
  const {readSheet} = await import('read-excel-file/browser');
  let rows;
  try { rows = await readSheet(file); }
  catch { throw new Error('Could not read this workbook. Save it as an .xlsx file and try again.'); }
  return demandFromRows(rows, days);
}
