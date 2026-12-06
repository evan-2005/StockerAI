import {defaults,factors} from './settings.js';
export function modelUrl(value, origin) {
  if (!value) return '';
  const url = new URL(value, origin);
  if (url.protocol !== 'https:' && !(url.origin === origin && url.protocol === 'http:')) {
    throw Error('Model connections require HTTPS or a local same-origin path.');
  }
  return url.href;
}

export function remotePolicy(endpoint, signal, settings=defaults) {
  return {
    create() {
      const runId = crypto.randomUUID();
      return {async decide(observation) {
        const response = await fetch(endpoint, {
          method: 'POST',
          headers: {'Content-Type':'application/json'},
          body: JSON.stringify({runId, observation}),
          signal: AbortSignal.any([signal, AbortSignal.timeout(60000)])
        });
        if (!response.ok) throw Error('Model API returned HTTP ' + response.status);
        let decision;
        try {
          decision = await response.json();
        } catch (error) {
          if (!(error instanceof SyntaxError)) throw error;
          throw Error('Model API returned invalid JSON. Check the configured decision endpoint.');
        }
        const orderQty = decision?.orderQty;
        if (!Number.isSafeInteger(orderQty) || orderQty < 0) throw Error('Model API must return a nonnegative integer orderQty.');
        return {proposed:orderQty, quantity:Math.round(orderQty*factors[settings.level])};
      }};
    }
  };
}
