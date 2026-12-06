export const defaults = {name:'',seller:0,level:'Balanced',maxUnits:120,holdPaused:true,
  ordersEnabled:true,dailyLimit:999,fillTarget:95,stockoutTarget:5,minimums:{}};
export const factors = {Cautious:0.75,Balanced:1,Assertive:1.25};
const integer = (n,min,max,fallback) => Number.isInteger(n) && n>=min && n<=max ? n : fallback;

export function normalize(value) {
  const s=value ?? {};
  const minimums={};
  for (const id of ['S1-clean-steady','S3-campaign-transfer','S5-regime-break']) {
    minimums[id]=Object.fromEntries(['A','B','C'].map(sku=>
      [sku,integer(s.minimums?.[id]?.[sku],1,999,1)]));
  }
  return {
    name:typeof s.name==='string'?s.name.slice(0,40):'',
    seller:integer(s.seller,0,2,0),level:Object.hasOwn(factors,s.level)?s.level:'Balanced',
    maxUnits:integer(s.maxUnits,0,999,120),holdPaused:s.holdPaused!==false,
    ordersEnabled:s.ordersEnabled!==false,dailyLimit:integer(s.dailyLimit,0,999,999),
    fillTarget:integer(s.fillTarget,0,100,95),stockoutTarget:integer(s.stockoutTarget,0,100,5),minimums
  };
}
export function readSettings() {
  try {return normalize(JSON.parse(localStorage.getItem('stockerai.preferences') ?? localStorage.getItem('nadi.preferences')));}
  catch {return normalize();}
}
export function orderDecision(proposed,settings,{minimum,cap,remaining,paused},factor=1) {
  const sized=Math.round(proposed*factor);
  const limit=Math.min(cap,settings.maxUnits,remaining);
  if (!sized) return {quantity:0,reason:'No order requested'};
  if (!settings.ordersEnabled) return {quantity:0,reason:'Replenishment paused'};
  if (paused && settings.holdPaused) return {quantity:0,reason:'Listing paused'};
  if (limit<minimum) return {quantity:0,reason:'Limit below minimum order'};
  const quantity=Math.min(limit,Math.max(sized,minimum));
  return {quantity,reason:quantity<sized?'Capped by order limits':quantity>sized?'Raised to minimum':'Within limits'};
}
