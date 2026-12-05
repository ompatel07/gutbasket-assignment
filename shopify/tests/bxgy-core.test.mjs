// Tests for the Buy X Get Y rules and the free-item queue (shopify/theme/assets/bxgy-core.js).
// Offline, no store needed:  node --test "shopify/tests/*.test.mjs"
// A longer run that saves its numbers: node shopify/tests/soak.mjs
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { cartInHtml, codesAfter, createSyncer, formatMoney, formItem, giftOf, instantKey, merge, pairPrice, plan, preview, readCart,
  refusedCode, wanted, withAdded } from '../theme/assets/bxgy-core.js';
import { FakeShop, randomFrom } from './fake_shop.mjs';
import { session, storeOffers, storeProducts, totals } from './shoppers.mjs';

// Variant ids for the test, named after the real products. These test offers overlap on purpose (Hazelnut
// is in two of them) to stress the free-item queue. The store's own 25 offers never overlap, because
// Shopify lets each unit count for one offer only: see "NO ITEM IS IN TWO OFFERS" in shopify/catalog.py.
const V = { PRESS: 101, MUG: 102, HZL: 201, VAN: 202, CLS: 203, MOC: 204, OAT: 205, MOKA: 301, ESP: 302,
  GRINDER: 401, SCALE: 402, SCOOP: 501, LOT1: 9001, LOT2: 9002, LOT3: 9003 };
const LOTS = 'Single-origin lots';
const TYPES = { [V.LOT1]: LOTS, [V.LOT2]: LOTS, [V.LOT3]: LOTS };
const OFFERS = [
  { id: 'press-mug', kind: 'gift', percent: 100, buy: { ids: [V.PRESS] }, buy_qty: 1, get: V.MUG, get_qty: 1, limit: 1 },
  { id: 'cold-brew-3-classic', kind: 'gift', percent: 100, buy: { ids: [V.HZL, V.VAN, V.MOC, V.OAT] }, buy_qty: 3,
    get: V.CLS, get_qty: 1, limit: 2 },
  { id: 'hazelnut-2-vanilla', kind: 'gift', percent: 100, buy: { ids: [V.HZL] }, buy_qty: 2, get: V.VAN, get_qty: 1, limit: 1 },
  { id: 'moka-espresso', kind: 'gift', percent: 50, buy: { ids: [V.MOKA] }, buy_qty: 1, get: V.ESP, get_qty: 1, limit: 1 },
  { id: 'lots-2-scoop', kind: 'gift', percent: 100, buy: { type: LOTS }, buy_qty: 2, get: V.SCOOP, get_qty: 1, limit: 1 },
  { id: 'grinder-scale', kind: 'gift', percent: 100, buy: { ids: [V.GRINDER] }, buy_qty: 1, get: V.SCALE, get_qty: 1, limit: 1 },
];
const SOLD_OUT = { [V.SCALE]: 0 };

let keys = 0;
function line(variant_id, quantity, gift = null) {
  keys += 1;
  return { key: `${variant_id}:${keys}`, variant_id, quantity, product_type: TYPES[variant_id] || '',
    properties: gift ? { _bxgy_gift: gift } : {} };
}

// --- the rules -------------------------------------------------------------------------------------
test('a French Press earns one free mug, added with the offer tag', () => {
  assert.deepEqual(plan([line(V.PRESS, 1)], OFFERS).add,
    [{ id: V.MUG, quantity: 1, properties: { _bxgy_gift: 'press-mug' } }]);
});

test('the free mug goes when the French Press goes', () => {
  const mug = line(V.MUG, 1, 'press-mug');
  assert.deepEqual(plan([mug], OFFERS), { add: [], update: { [mug.key]: 0 } });
});

test('a mug the customer added themselves already gets the discount: nothing is added', () => {
  assert.deepEqual(plan([line(V.PRESS, 1), line(V.MUG, 1)], OFFERS), { add: [], update: {} });
});

test('the per-order limit caps free items', () => {
  const lines = [line(V.HZL, 9)]; // 3 sets of 3, limit 2; plus 2 hazelnut earns 1 vanilla (limit 1)
  const { add } = plan(lines, OFFERS);
  assert.equal(add.find((a) => a.properties._bxgy_gift === 'cold-brew-3-classic').quantity, 2);
  assert.equal(add.find((a) => a.properties._bxgy_gift === 'hazelnut-2-vanilla').quantity, 1);
});

test('half-price items are never added for the customer', () => {
  assert.deepEqual(plan([line(V.MOKA, 1)], OFFERS), { add: [], update: {} });
});

test('free items never count towards another offer', () => {
  // 2 paid Hazelnut and a free Vanilla: the free Vanilla must not complete "buy 3 cold brew".
  const lines = [line(V.HZL, 2), line(V.VAN, 1, 'hazelnut-2-vanilla')];
  assert.equal(wanted(lines, OFFERS[1]), 0);
  assert.deepEqual(plan(lines, OFFERS), { add: [], update: {} });
});

test('a group offer matches every product of its type, whatever the product', () => {
  assert.equal(wanted([line(V.LOT1, 1), line(V.LOT3, 1)], OFFERS[4]), 1);
  assert.equal(wanted([line(V.LOT1, 1)], OFFERS[4]), 0);
});

test('two free lines for one offer are folded into one', () => {
  const a = line(V.MUG, 1, 'press-mug');
  const b = line(V.MUG, 1, 'press-mug');
  assert.deepEqual(plan([line(V.PRESS, 1), a, b], OFFERS).update, { [a.key]: 1, [b.key]: 0 });
});

test('a sold-out free item is skipped instead of retried', () => {
  assert.deepEqual(plan([line(V.GRINDER, 1)], OFFERS, new Set(['grinder-scale'])), { add: [], update: {} });
});

test('merge replaces lines /cart/add.js sent back and appends new ones', () => {
  const press = line(V.PRESS, 1);
  const mug = line(V.MUG, 1, 'press-mug');
  const merged = merge([press, mug], [{ ...mug, quantity: 2 }, line(V.ESP, 1)]);
  assert.deepEqual(merged.map((l) => [l.variant_id, l.quantity]), [[V.PRESS, 1], [V.MUG, 2], [V.ESP, 1]]);
});

test('giftOf reads the tag from cart lines and from the page data', () => {
  assert.equal(giftOf({ properties: { _bxgy_gift: 'x' } }), 'x');
  assert.equal(giftOf({ gift: 'y' }), 'y');
  assert.equal(giftOf({ properties: {} }), null);
});

// --- the queue against a cart with random delays ---------------------------------------------------------
const SESSIONS = 400;

test(`${SESSIONS} fast shoppers with crossing requests: every free item is right at the end`, async () => {
  const buyable = [V.PRESS, V.MUG, V.HZL, V.VAN, V.CLS, V.MOC, V.OAT, V.MOKA, V.ESP, V.GRINDER, V.LOT1, V.LOT2, V.LOT3];
  const runs = await Promise.all(Array.from({ length: SESSIONS }, (_, i) =>
    session(i + 1, { offers: OFFERS, types: TYPES, stock: SOLD_OUT, buyable })));
  const failures = runs.map((r, i) => r.problems.length && `seed ${i + 1}: ${r.problems.join('; ')}`).filter(Boolean);
  assert.deepEqual(failures.slice(0, 5), []);
  const total = totals(runs);
  const extra = (total.add + total.update + total.read) / total.customer;
  console.log(`  ${SESSIONS} sessions, ${total.customer} shopper requests; ours: ${total.add} adds, ${total.update} updates, ` +
    `${total.read} re-reads (${extra.toFixed(2)} per shopper request)`);
  assert.ok(extra < 1, 'the queue must send fewer requests than the shopper');
});

test('a burst of 6 quick taps ends with exactly 2 free Classic and 1 free Vanilla', async () => {
  const shop = new FakeShop({ latency: 15, random: randomFrom(42) });
  const syncer = createSyncer({ offers: OFFERS, post: shop.post, read: shop.read, announce: () => {} });
  const change = async (action) => {
    const ticket = syncer.begin();
    const lines = await action();
    syncer.finish();
    syncer.schedule(lines, ticket);
  };
  await change(() => shop.customerAdd(V.HZL, 1));
  const key = shop.lines[0].key;
  // Horizon sends the shopper's changes one after another; the queue's own requests run between them.
  for (const quantity of [2, 3, 4, 5, 6]) await change(() => shop.customerSet(key, quantity));
  await syncer.idle();
  assert.equal(shop.units(V.HZL), 6); // the shopper's 6 Hazelnut packs (free items are other products)
  const free = (offer) => shop.lines.filter((l) => giftOf(l) === offer).reduce((s, l) => s + l.quantity, 0);
  assert.equal(free('cold-brew-3-classic'), 2);
  assert.equal(free('hazelnut-2-vanilla'), 1);
  assert.ok(shop.calls.add + shop.calls.update <= 4, `took ${shop.calls.add + shop.calls.update} writes`);
});

test('a sold-out free item is asked for once, then left alone', async () => {
  const shop = new FakeShop({ stock: SOLD_OUT, latency: 2 });
  const syncer = createSyncer({ offers: OFFERS, post: shop.post, read: shop.read, announce: () => {} });
  const change = async (action) => {
    const ticket = syncer.begin();
    const lines = await action();
    syncer.finish();
    syncer.schedule(lines, ticket);
    await syncer.idle();
  };
  await change(() => shop.customerAdd(V.GRINDER, 1));
  for (let i = 0; i < 5; i += 1) await change(() => shop.customerAdd(V.PRESS, 1));
  assert.equal(shop.calls.add, 2); // the scale once (refused), the mug once
  assert.ok(syncer.unavailable.has('grinder-scale'));
  assert.ok(shop.lines.some((l) => giftOf(l) === 'press-mug'));
});

// --- speed --------------------------------------------------------------------------------------------
test('deciding stays far under a millisecond with 25 offers and a 100-line cart', () => {
  const offers = Array.from({ length: 25 }, (_, i) => (i % 2
    ? { id: `t${i}`, kind: 'gift', percent: 100, buy: { type: LOTS }, buy_qty: 2, get: 7000 + i, get_qty: 1, limit: 1 }
    : { id: `i${i}`, kind: 'gift', percent: 100, buy: { ids: Array.from({ length: 6 }, (_, k) => 100 + i * 6 + k) },
      buy_qty: 2, get: 7000 + i, get_qty: 1, limit: 1 }));
  const types = {};
  const lines = Array.from({ length: 100 }, (_, i) => {
    const id = i % 3 ? 100 + i : 9000 + i;
    if (!(i % 3)) types[id] = LOTS;
    return { ...line(id, 1 + (i % 4)), product_type: types[id] || '' };
  });
  const rounds = 5000;
  const start = performance.now();
  for (let i = 0; i < rounds; i += 1) plan(lines, offers);
  const each = (performance.now() - start) / rounds;
  console.log(`  plan(): ${(each * 1000).toFixed(1)} microseconds for 100 lines x 25 offers`);
  assert.ok(each < 1, `${each} ms`);
});

// --- "buy N, get M free" on the same items ----------------------------------------------------------------
const J = { CLASSIC: 601, HAZEL: 602, DECAF: 603 };
const JARS = { id: 'jars-b2g1', kind: 'same', percent: 100, buy: { ids: [J.CLASSIC, J.HAZEL, J.DECAF] }, buy_qty: 2,
  get: null, get_qty: 1, limit: null };
const DRIP = { id: 'drip-b4g2', kind: 'same', percent: 100, buy: { type: 'Drip bags' }, buy_qty: 4, get: null, get_qty: 2, limit: null };
const priced = (variant_id, quantity, price, gift = null) => ({ ...line(variant_id, quantity, gift), original_price: price });
const drip = (variant_id, quantity, price) => ({ ...priced(variant_id, quantity, price), product_type: 'Drip bags' });

test('buy 2 get 1: the free unit is added only when it finishes a set, so it is always free', () => {
  const own = (n) => wanted([priced(J.CLASSIC, n, 500)], JARS);
  assert.deepEqual([1, 2, 3, 4, 5, 6].map(own), [0, 1, 0, 0, 1, 0]);
  // 3 jars: Shopify already makes one free. Adding a 4th would cost the customer a jar they did not choose.
});

test('buy 4 get 2: own 4 adds 2, own 5 adds 1, own 6 adds none', () => {
  assert.deepEqual([4, 5, 6, 3].map((n) => wanted([drip(9101, n, 300)], DRIP)), [2, 1, 0, 0]);
});

test("the free unit is a copy of the customer's cheapest item, the one Shopify makes free", () => {
  const lines = [priced(J.HAZEL, 1, 650), priced(J.DECAF, 1, 600)];
  assert.deepEqual(plan(lines, [JARS]).add, [{ id: J.DECAF, quantity: 1, properties: { _bxgy_gift: 'jars-b2g1' } }]);
});

test('a free unit that is no longer the cheapest item is swapped for the cheapest', () => {
  const free = priced(J.HAZEL, 1, 650, 'jars-b2g1');
  const lines = [priced(J.HAZEL, 1, 650), priced(J.DECAF, 1, 600), free];
  assert.deepEqual(plan(lines, [JARS]), {
    add: [{ id: J.DECAF, quantity: 1, properties: { _bxgy_gift: 'jars-b2g1' } }], update: { [free.key]: 0 } });
});

test('when the customer adds the third jar themselves, the free one is taken back out', () => {
  const free = priced(J.CLASSIC, 1, 500, 'jars-b2g1');
  assert.deepEqual(plan([priced(J.CLASSIC, 3, 500), free], [JARS]), { add: [], update: { [free.key]: 0 } });
});

test("withAdded grows the customer's own line or adds a new one, never a free line", () => {
  const free = priced(J.CLASSIC, 1, 500, 'jars-b2g1');
  const own = priced(J.CLASSIC, 2, 500);
  const more = withAdded([own, free], { variant_id: J.CLASSIC });
  assert.equal(more.find((l) => l.key === own.key).quantity, 3);
  assert.equal(more.find((l) => l.key === free.key).quantity, 1);
  const added = withAdded([own], { variant_id: J.HAZEL, product_type: '', original_price: 650 });
  assert.equal(added.length, 2);
  assert.equal(added[1].variant_id, J.HAZEL);
  assert.equal(withAdded([own], { variant_id: J.CLASSIC }, 3)[0].quantity, 5); // a product page can add several
  assert.equal(withAdded([], { variant_id: J.HAZEL }, 2)[0].quantity, 2);
});

test('formItem reads a product form as one JSON item, and leaves any form it does not know to the theme', () => {
  const form = [['form_type', 'product'], ['utf8', '✓'], ['id', '101'], ['quantity', '2'], ['product-id', '9'],
    ['section-id', 'main'], ['sections', 'cart-drawer-section']];
  assert.deepEqual(formItem(form), { id: 101, quantity: 2 });
  assert.deepEqual(formItem([['id', '101'], ['properties[Engraving]', 'Om'], ['selling_plan', '']]),
    { id: 101, quantity: 1, properties: { Engraving: 'Om' } });
  assert.deepEqual(formItem([['id', '101'], ['selling_plan', '77']]), { id: 101, quantity: 1, selling_plan: 77 });
  assert.equal(formItem([['id', '101'], ['some-app-field', 'x']]), null, 'an unknown field: the theme sends the form');
  assert.equal(formItem([['id', '101'], ['properties[Photo]', { name: 'photo.png' }]]), null, 'a file');
  assert.equal(formItem([['quantity', '1']]), null, 'no variant');
  assert.equal(formItem([['id', '101'], ['quantity', '0']]), null);
  assert.equal(formItem([['id', '101'], ['quantity', '1.5']]), null);
});

test('cartInHtml finds the cart the drawer carries, and refuses one that is missing or incomplete', () => {
  const cart = { token: 't', currency: 'USD', item_count: 2, total_price: 4500,
    items: [{ key: '101:a', id: 101, variant_id: 101, quantity: 1, final_line_price: 4500, product_type: 'Brewers',
      original_price: 4500, properties: { _bxgy_gift: null } },
    { key: '102:b', id: 102, variant_id: 102, quantity: 1, final_line_price: 0, product_type: 'Mugs',
      original_price: 900, properties: { _bxgy_gift: 'press-mug' } }] };
  const html = (json) => `<div id="cart-drawer"><ul></ul><script type="application/json" data-bxgy-cart>${json}</script><p>more</p></div>`;
  assert.deepEqual(cartInHtml(html(JSON.stringify(cart))), cart);
  assert.equal(giftOf(cartInHtml(html(JSON.stringify(cart))).items[1]), 'press-mug');
  assert.equal(cartInHtml('<div>no cart here</div>'), null);
  assert.equal(cartInHtml(undefined), null);
  assert.equal(cartInHtml(html('{"items": [')), null, 'cut short');
  assert.equal(cartInHtml(html(JSON.stringify({ ...cart, currency: null }))), null, 'the theme needs the currency');
  const noPrice = { ...cart, items: [{ ...cart.items[0], final_line_price: undefined }] };
  assert.equal(cartInHtml(html(JSON.stringify(noPrice))), null);
});

test('quiet() is true only while nothing else changes the cart and no sync is queued', async () => {
  const shop = new FakeShop({ latency: 5 });
  const syncer = createSyncer({ offers: [], post: shop.post, read: shop.read, announce: () => {} });
  assert.equal(syncer.quiet(), true);
  syncer.begin(); // the caller's own change
  assert.deepEqual([syncer.quiet(), syncer.quiet(1)], [false, true]);
  syncer.begin(); // and another one
  assert.equal(syncer.quiet(1), false);
  syncer.finish();
  syncer.finish();
  const running = syncer.schedule(null); // reads the cart first
  assert.equal(syncer.quiet(), false);
  await running;
  await syncer.idle();
  assert.equal(syncer.quiet(), true);
});

// --- coupon codes ------------------------------------------------------------------------------------------
test('applying an order coupon replaces the other order coupon and keeps every other code', () => {
  const order = ['SAVE5', 'BREW10', 'BREW15'];
  assert.deepEqual(codesAfter([], 'BREW10', order), ['BREW10']);
  assert.deepEqual(codesAfter(['FREESHIP', 'save5'], 'BREW10', order), ['FREESHIP', 'BREW10']);
  assert.deepEqual(codesAfter(['BREW10', 'MYCODE'], 'BREW10', order), ['MYCODE', 'BREW10'], 'never twice');
});

test('a code is refused only when Shopify says it is not applicable', () => {
  assert.equal(refusedCode({ discount_codes: [{ code: 'brew15', applicable: false }] }, 'BREW15'), true);
  assert.equal(refusedCode({ discount_codes: [{ code: 'BREW15', applicable: true }] }, 'BREW15'), false);
  assert.equal(refusedCode({}, 'BREW15'), false);
});

// --- the offers the store really runs (generated by shopify/theme.py) ---------------------------------
test('every offer the store runs works with crossing requests: gifts and "buy N, get M free"', async () => {
  const offers = storeOffers();
  assert.equal(offers.length, 22, 'the 22 offers whose free items the drawer adds (the 3 pairs add nothing)');
  assert.ok(offers.every((o) => (o.buy.ids || o.buy.type) && (o.kind === 'same' ? o.get === null : Number.isInteger(o.get))),
    'offers in the current format');
  const { types, prices, buyable } = storeProducts(offers);
  const runs = await Promise.all(Array.from({ length: 150 }, (_, i) =>
    session(1000 + i, { offers, types, prices, buyable, actions: 30 })));
  assert.deepEqual(runs.flatMap((r) => r.problems).slice(0, 5), []);
});

test('the queue never adds back a free item the shopper declined, until "Add it back" allows it again', async () => {
  const shop = new FakeShop({ latency: 2, stock: SOLD_OUT });
  const declined = new Set(['press-mug']);
  const syncer = createSyncer({ offers: OFFERS, post: shop.post, read: shop.read, announce: () => {}, declined });
  syncer.schedule(await shop.customerAdd(V.PRESS, 1));
  await syncer.idle();
  assert.equal(shop.lines.filter((l) => giftOf(l) === 'press-mug').length, 0);
  assert.deepEqual([...syncer.skipped()], ['press-mug']);
  declined.delete('press-mug'); // "Add it back"
  syncer.schedule(shop.copy());
  await syncer.idle();
  assert.equal(shop.lines.filter((l) => giftOf(l) === 'press-mug').length, 1);
});

// ---- Instant lines: the cart worked out before Shopify answers (bxgy-cart.js draws it in the drawer) ----

test('formatMoney writes cents as the shop\'s money format does', () => {
  assert.equal(formatMoney(1399, '${{amount}}'), '$13.99');
  assert.equal(formatMoney(6394, '${{amount}} USD'), '$63.94 USD');
  assert.equal(formatMoney(0, '${{amount}}'), '$0.00');
  assert.equal(formatMoney(123456789, '${{ amount }}'), '$1,234,567.89');
  assert.equal(formatMoney(123456, '{{amount_no_decimals}} kr'), '1,235 kr');
  assert.equal(formatMoney(123456, '€{{amount_with_comma_separator}}'), '€1.234,56');
  assert.equal(formatMoney(123456, '{{amount_no_decimals_with_comma_separator}} ₫'), '1.235 ₫');
  assert.equal(formatMoney(123456, "CHF {{amount_with_apostrophe_separator}}"), "CHF 1'234.56");
  assert.equal(formatMoney(1399, 'Rs. {{amount}}'), 'Rs. 13.99');
  assert.equal(formatMoney(1399, '{{unknown}}'), '{{unknown}}', 'an unknown placeholder is left as it is');
});

test('readCart takes the drawer\'s cart JSON only when every field the drawing needs is there', () => {
  const good = { currency: 'USD', item_count: 1, total_price: 1399, items: [{ key: '101:a', variant_id: 101, quantity: 1, final_line_price: 1399 }] };
  assert.deepEqual(readCart(JSON.stringify(good)), good);
  assert.equal(readCart('{not json'), null);
  assert.equal(readCart(JSON.stringify({ ...good, currency: 'US' })), null);
  assert.equal(readCart(JSON.stringify({ ...good, total_price: 13.99 })), null);
  assert.equal(readCart(JSON.stringify({ ...good, items: [{ ...good.items[0], key: 5 }] })), null);
  assert.equal(readCart(JSON.stringify({ ...good, items: [{ ...good.items[0], final_line_price: -1 }] })), null);
});

const PAIR = { id: 'jar-100-pair', kind: 'pair', percent: 50, buy: { ids: [V.LOT1] }, buy_qty: 1, get: null, get_qty: 1, limit: null };
const shown = (items) => ({ currency: 'USD', item_count: items.reduce((s, l) => s + l.quantity, 0),
  total_price: items.reduce((s, l) => s + l.final_line_price, 0), items });

// The store's own answers on 5 December (French Press $13.99, Daily Brew mug $3.99, coffee jar 100 g $2.00):
// these tests copy what Shopify did, line by line.
const PRESS_MUG = { id: 'press-mug', kind: 'gift', percent: 100, buy: { ids: [V.PRESS] }, buy_qty: 1, get: V.MUG, get_qty: 1, limit: 1,
  title: 'Buy a French Press, get a Daily Brew mug free' };
const shopLine = (key, variant_id, quantity, final_line_price, original_price, gift = null, discounts = []) =>
  ({ key, variant_id, quantity, final_line_price, original_price, product_type: '', properties: { _bxgy_gift: gift }, discounts });

test('preview: a French Press and its free mug from an empty cart: the mug on top, both naming the offer', () => {
  const view = preview(shown([]), [{ id: V.PRESS, quantity: 1, unit: 1399 }, { id: V.MUG, quantity: 1, gift: 'press-mug', unit: 0, original: 399 }],
    [PRESS_MUG]);
  assert.deepEqual(view.cart.items.map((l) => [l.variant_id, l.final_line_price]), [[V.MUG, 0], [V.PRESS, 1399]], 'the last one sent ends on top');
  assert.deepEqual(view.fresh.map((l) => [l.id, l.gift, l.unit, l.original, l.names]), [
    [V.MUG, 'press-mug', 0, 399, [PRESS_MUG.title]], [V.PRESS, null, 1399, 1399, [PRESS_MUG.title]]]);
  assert.deepEqual([view.cart.item_count, view.cart.total_price], [2, 1399]);
  assert.deepEqual(view.grown, []);
  assert.ok(view.fresh.every((l) => l.key.startsWith('instant:')));
});

test('preview: a second French Press goes on a line of its own, just above the one that carries the offer', () => {
  const cart = shown([shopLine('mug:a', V.MUG, 1, 0, 399, 'press-mug', [PRESS_MUG.title]), shopLine('press:a', V.PRESS, 1, 1399, 1399, null, [PRESS_MUG.title])]);
  const view = preview(cart, [{ id: V.PRESS, quantity: 1, unit: 1399 }], [PRESS_MUG]);
  assert.deepEqual(view.cart.items.map((l) => l.key.startsWith('instant:') ? 'new' : l.key), ['mug:a', 'new', 'press:a']);
  assert.deepEqual(view.fresh.map((l) => [l.id, l.quantity, l.line_price, l.names]), [[V.PRESS, 1, 1399, []]]);
  assert.deepEqual(view.grown, []);
  assert.deepEqual([view.cart.item_count, view.cart.total_price], [3, 2798]);
  assert.equal(cart.items.length, 2, 'the cart given is not changed');
});

test('preview: more of an item no offer touches adds to its line, at the line\'s own price per unit', () => {
  const cart = shown([shopLine('hse:a', V.OAT, 2, 798, 499)]);
  const view = preview(cart, [{ id: V.OAT, quantity: 1, unit: null }]);
  assert.deepEqual(view.grown.map((l) => [l.key, l.quantity, l.line_price, l.unit]), [['hse:a', 3, 1197, 399]]);
  assert.deepEqual([view.fresh, view.cart.total_price, view.cart.item_count], [[], 1197, 3]);
  // A free line of the same item is never the shopper's line, and more free units add to the free line.
  assert.equal(preview(cart, [{ id: V.OAT, quantity: 1, gift: 'x', unit: 0 }]).fresh.length, 1);
  const free = shown([shopLine('f:a', V.OAT, 1, 0, 499, 'x', ['Free'])]);
  assert.deepEqual(preview(free, [{ id: V.OAT, quantity: 1, gift: 'x', unit: 0 }]).grown.map((l) => [l.quantity, l.line_price]), [[2, 0]]);
});

test('preview: a second Add before Shopify answers builds on the first one\'s drawn lines', () => {
  const first = preview(shown([]), [{ id: V.ESP, quantity: 1, unit: 700 }]);
  const second = preview(first.cart, [{ id: V.ESP, quantity: 1, unit: 700 }]);
  assert.deepEqual(second.grown.map((l) => [l.key, l.quantity, l.line_price]), [[instantKey(V.ESP, null, 0), 2, 1400]]);
  assert.deepEqual([second.cart.item_count, second.cart.total_price], [2, 1400]);
  const third = preview(second.cart, [{ id: V.MUG, quantity: 1, unit: 399 }]);
  assert.equal(third.fresh[0].key, instantKey(V.MUG, null, 1), 'every drawn line has a key of its own');
});

test('pairPrice: a "second one half price" line costs one and a half for each pair', () => {
  const jar = (quantity, gift = null) => ({ variant_id: V.LOT1, quantity, original_price: 1000, properties: { _bxgy_gift: gift } });
  assert.deepEqual([1, 2, 3, 4, 5].map((n) => pairPrice(jar(n), [PAIR])), [1000, 1500, 2500, 3000, 4000]);
  assert.equal(pairPrice(jar(2), [{ ...PAIR, limit: 1 }]), 1500);
  assert.equal(pairPrice({ ...jar(4) }, [{ ...PAIR, limit: 1 }]), 3500, 'the limit caps the pairs');
  assert.equal(pairPrice(jar(2), []), null, 'no pair offer: the line keeps its price per unit');
  assert.equal(pairPrice({ variant_id: V.LOT1, quantity: 2 }, [PAIR]), null, 'price not known');
  assert.equal(pairPrice(jar(2, 'x'), [PAIR]), null, 'a free line is not a pair');
});

test('preview: the second coffee jar: a full-price line on top, the first jar now at half price, both naming the offer', () => {
  const jar = { ...PAIR, title: 'Buy 2 Coffee Jars (100 g), get the second at half price' };
  const one = shown([shopLine('j:a', V.LOT1, 1, 200, 200)]);
  const view = preview(one, [{ id: V.LOT1, quantity: 1, unit: 200 }], [jar]);
  // As the store answered: [$2.00 with the offer's name, $1.00 "sale" with $2.00 struck out, also named].
  assert.deepEqual(view.cart.items.map((l) => [l.final_line_price, l.discounts]), [[200, [jar.title]], [100, [jar.title]]]);
  assert.deepEqual(view.grown.map((l) => [l.key, l.quantity, l.unit, l.original, l.names]), [['j:a', 1, 100, 200, [jar.title]]]);
  assert.deepEqual([view.cart.total_price, view.cart.item_count], [300, 2]);
  // A third jar has no pair yet: full price, no name; the two before keep theirs.
  const third = preview(view.cart, [{ id: V.LOT1, quantity: 1, unit: 200 }], [jar]);
  assert.deepEqual(third.cart.items.map((l) => [l.final_line_price, l.discounts.length]), [[200, 0], [200, 1], [100, 1]]);
  assert.equal(third.cart.total_price, 500);
  // Two jars at once from an empty cart: drawn as one line at the pair's price.
  const fresh = preview(shown([]), [{ id: V.LOT1, quantity: 2, unit: 200 }], [jar]);
  assert.deepEqual([fresh.fresh[0].line_price, fresh.fresh[0].names, fresh.cart.total_price], [300, [jar.title], 300]);
});
