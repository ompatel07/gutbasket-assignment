/**
 * Simulated shoppers for the free-item queue, used by the tests and by soak.mjs.
 * Each shopper taps quickly on a FakeShop cart: adds, changes and removals, many of them overlapping, while
 * the queue adds and removes free items. At the end every free item must match the cart exactly.
 */
import { readFileSync } from 'node:fs';
import { cheapest, createSyncer, giftOf, unitPrice, wanted } from '../theme/assets/bxgy-core.js';
import { FakeShop, randomFrom } from './fake_shop.mjs';

/** What is wrong with the free items in a cart, as sentences; empty when everything is right. */
export function problems(lines, offers, skip) {
  const out = [];
  for (const offer of offers) {
    const tagged = lines.filter((l) => giftOf(l) === offer.id);
    const have = tagged.reduce((sum, l) => sum + l.quantity, 0);
    if (offer.percent !== 100) {
      if (have) out.push(`${offer.id}: a half-price item was added for the customer`);
      continue;
    }
    const want = skip.has(offer.id) ? 0 : wanted(lines, offer);
    if (have !== want) out.push(`${offer.id}: ${have} free, should be ${want}`);
    if (tagged.length > 1) out.push(`${offer.id}: ${tagged.length} free lines`);
    if (offer.kind === 'same' && have) {
      // Shopify makes the cheapest units free: the free line must be a copy of the customer's cheapest item.
      const best = cheapest(lines, offer.buy);
      if (best && tagged.some((l) => l.variant_id !== best.variant_id || unitPrice(l) !== unitPrice(best))) {
        out.push(`${offer.id}: the free unit is not a copy of the customer's cheapest item`);
      }
    }
  }
  return out;
}

/** One shopper. Returns what went wrong (if anything) and the requests each side sent.
 * `makeSyncer` lets guard_check.mjs run a changed copy of the queue. */
export async function session(seed, { offers, types = {}, stock = {}, prices = {}, buyable, actions = 25, latency = 20,
  makeSyncer = createSyncer }) {
  const random = randomFrom(seed);
  const shop = new FakeShop({ types, stock, prices, latency, random });
  const syncer = makeSyncer({ offers, post: shop.post, read: shop.read, announce: () => {},
    onError: (error) => { throw error; } });
  const pick = (list) => list[Math.floor(random() * list.length)];
  const taps = [];
  const tap = async (action) => {
    const ticket = syncer.begin(); // the theme announces the change as its request starts
    const lines = await action();
    syncer.finish();
    if (lines) syncer.schedule(lines, ticket);
  };
  for (let i = 0; i < actions; i += 1) {
    const own = shop.lines.filter((l) => !giftOf(l));
    const roll = random();
    if (roll < 0.5 || !own.length) taps.push(tap(() => shop.customerAdd(pick(buyable), 1 + Math.floor(random() * 3))));
    else if (roll < 0.85) {
      const target = pick(own);
      taps.push(tap(() => shop.customerSet(target.key, target.quantity + (random() < 0.5 ? 1 : -1))));
    } else taps.push(tap(() => shop.customerSet(pick(own).key, 0)));
    if (random() < 0.7) await new Promise((resolve) => setTimeout(resolve, random() * latency)); // the rest overlap
  }
  await Promise.all(taps);
  await syncer.idle();
  return { problems: problems(shop.lines, offers, syncer.unavailable), calls: shop.calls, lines: shop.lines.length };
}

/** Adds up the request counts of many sessions. */
export function totals(runs) {
  return runs.reduce((sum, r) => {
    for (const k of Object.keys(r.calls)) sum[k] = (sum[k] || 0) + r.calls[k];
    return sum;
  }, {});
}

/** The offers the script runs (gifts, free and half price, and "buy N, get M free"), from the snippet
 * theme.py generated. */
export function storeOffers() {
  const text = readFileSync(new URL('../theme/snippets/bxgy-data.liquid', import.meta.url), 'utf8');
  const start = text.indexOf('{"offers": ') + '{"offers": '.length;
  return JSON.parse(text.slice(start, text.indexOf(',\n"cart"'))).filter((o) => o.kind === 'gift' || o.kind === 'same');
}

/** Products a shopper can buy for those offers: every listed item, and 3 made-up products per type, each
 * with a price from 1 to 30 dollars (so the cheapest-item rule of "buy N, get M free" is exercised). */
export function storeProducts(offers) {
  const types = {};
  const buyable = new Set();
  offers.forEach((offer, i) => {
    if (offer.buy.ids) offer.buy.ids.forEach((id) => buyable.add(id));
    else {
      for (let k = 0; k < 3; k += 1) {
        types[800000 + i * 10 + k] = offer.buy.type;
        buyable.add(800000 + i * 10 + k);
      }
    }
    if (offer.get) buyable.add(offer.get);
  });
  const prices = {};
  for (const id of buyable) prices[id] = 100 * (1 + (id % 30));
  return { types, prices, buyable: [...buyable] };
}
