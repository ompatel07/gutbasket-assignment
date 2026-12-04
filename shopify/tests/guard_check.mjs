// Shows the re-read rule in bxgy-core.js is needed: the same simulated shoppers, once with the real queue
// and once with a copy that always trusts the cart a change brought back. Saves shopify/results/guard_check.json.
//   node shopify/tests/guard_check.mjs          (2,000 shoppers each way)
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { createSyncer } from '../theme/assets/bxgy-core.js';
import { session, storeOffers, storeProducts } from './shoppers.mjs';

const RULE = 'lines && upToDate(ticket) ? lines';
const source = readFileSync(new URL('../theme/assets/bxgy-core.js', import.meta.url), 'utf8');
if (source.split(RULE).length !== 2) throw new Error('the re-read rule changed: update RULE in guard_check.mjs');
const changed = await import('data:text/javascript,' + encodeURIComponent(source.replace(RULE, 'lines ? lines')));

const shoppers = Number(process.argv[2] || 2000);
const offers = storeOffers();
const { types, prices, buyable } = storeProducts(offers);

async function wrong(makeSyncer) {
  let count = 0;
  for (let first = 0; first < shoppers; first += 500) {
    const runs = await Promise.all(Array.from({ length: Math.min(500, shoppers - first) }, (_, i) =>
      session(first + i + 1, { offers, types, prices, buyable, actions: 30, makeSyncer })));
    count += runs.filter((r) => r.problems.length).length;
  }
  return count;
}

const result = {
  shoppers,
  wrong_with_the_rule: await wrong(createSyncer),
  wrong_without_the_rule: await wrong(changed.createSyncer),
};
mkdirSync(new URL('../results/', import.meta.url), { recursive: true });
writeFileSync(new URL('../results/guard_check.json', import.meta.url), JSON.stringify(result, null, 2));
console.log(JSON.stringify(result, null, 2));
process.exit(result.wrong_with_the_rule === 0 && result.wrong_without_the_rule > 0 ? 0 : 1);
