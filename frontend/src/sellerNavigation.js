// Keep the overview selection across sections. SKU and movement date belong only to a detail link.
export function sellerLink(path, shop, detail = {}, hash = location.hash) {
  const current = new URLSearchParams(hash.split('?')[1]);
  const next = new URLSearchParams({shop: String(shop)});
  for (const key of ['date','end','period','list']) {
    if (current.has(key)) next.set(key,current.get(key));
  }
  for (const [key,value] of Object.entries(detail)) next.set(key,String(value));
  return '#' + path + '?' + next;
}
