// A long run of simulated shoppers against the store's real offers, plus the speed of deciding.
// Saves the numbers to shopify/results/soak.json for the README.
//   node shopify/tests/soak.mjs                 (5,000 shoppers)
//   node shopify/tests/soak.mjs 20000           (more)
import { mkdirSync, writeFileSync } from 'node:fs';
import { plan } from '../theme/assets/bxgy-core.js';
import { session, storeOffers, storeProducts, totals } from './shoppers.mjs';

const shoppers = Number(process.argv[2] || 5000);
const offers = storeOffers();
const { types, prices, buyable } = storeProducts(offers);

// 1. Shoppers, 500 at a time, each tapping 30 times with requests crossing (up to 20 ms each way).
const started = performance.now();
const runs = [];
for (let first = 0; first < shoppers; first += 500) {
  const batch = Array.from({ length: Math.min(500, shoppers - first) }, (_, i) =>
    session(first + i + 1, { offers, types, prices, buyable, actions: 30 }));
  runs.push(...(await Promise.all(batch)));
}
const seconds = (performance.now() - started) / 1000;
const total = totals(runs);
const wrong = runs.filter((r) => r.problems.length);

// 2. Deciding: a cart of 10, 50 and 100 lines against the store's offers.
function timeCart(size) {
  const lines = Array.from({ length: size }, (_, i) => ({ key: `k${i}`, variant_id: buyable[i % buyable.length],
    product_type: types[buyable[i % buyable.length]] || '', original_price: prices[buyable[i % buyable.length]],
    quantity: 1 + (i % 3), properties: {} }));
  const rounds = 20000;
  const t = performance.now();
  for (let i = 0; i < rounds; i += 1) plan(lines, offers);
  return Number((((performance.now() - t) / rounds) * 1000).toFixed(1)); // microseconds
}

const result = {
  shoppers,
  gift_offers: offers.length,
  shopper_requests: total.customer,
  queue_requests: { add: total.add, update: total.update, reread: total.read },
  queue_requests_per_shopper_request: Number(((total.add + total.update + total.read) / total.customer).toFixed(3)),
  shoppers_with_a_wrong_free_item: wrong.length,
  first_problems: wrong.slice(0, 3).map((r) => r.problems),
  seconds: Number(seconds.toFixed(1)),
  decide_microseconds: { '10 lines': timeCart(10), '50 lines': timeCart(50), '100 lines': timeCart(100) },
  node: process.version,
};
mkdirSync(new URL('../results/', import.meta.url), { recursive: true });
writeFileSync(new URL('../results/soak.json', import.meta.url), JSON.stringify(result, null, 2));
console.log(JSON.stringify(result, null, 2));
process.exit(wrong.length ? 1 : 0);
