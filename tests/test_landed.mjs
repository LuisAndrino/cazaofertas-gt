import assert from 'node:assert/strict';
globalThis.window = {};
await import('../docs/landed.js');
const {estimate} = window.CZLanded;
const options = {usd: 100, rate: 7.75, shippingUsd: 10, daiPct: 5, iva: true};
assert.deepEqual(estimate(options), {
  subtotalUsd: 110, daiUsd: 5.5, ivaUsd: 13.86, totalUsd: 129.36, totalGtq: 1002.54
});
assert.deepEqual(estimate({...options, iva:false}), {
  subtotalUsd: 110, daiUsd: 5.5, ivaUsd: 0, totalUsd: 115.5, totalGtq: 895.13
});
assert.equal(estimate({...options, shippingUsd:0, daiPct:0}).totalGtq, 868);
