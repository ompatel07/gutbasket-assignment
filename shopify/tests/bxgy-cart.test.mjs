// Runs the script exactly as theme.py uploads it (bxgy-cart.js with bxgy-core.js inside) against a
// stand-in page and the fake cart: Horizon's cart events, Shopify's cart API, the half-price button.
// It checks the wiring that the core tests cannot see. Offline: node --test "shopify/tests/*.test.mjs"
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { giftOf } from '../theme/assets/bxgy-core.js';
import { FakeShop } from './fake_shop.mjs';

const SHOPIFY = fileURLToPath(new URL('..', import.meta.url));
const bundle = execFileSync('python', ['-c', 'from theme import cart_script; import sys; sys.stdout.write(cart_script())'],
  { cwd: SHOPIFY, encoding: 'utf8', env: { ...process.env, PYTHONIOENCODING: 'utf-8' } });
const EVENTS_IMPORT = "import { CartLinesUpdateEvent, StandardEvents } from '@shopify/events';";
assert.equal(bundle.split(EVENTS_IMPORT).length, 2, 'the script imports @shopify/events once');

// Stand-ins for what Horizon's @shopify/events gives the script.
const EVENTS_STUB = `
const StandardEvents = { cartLinesUpdate: 'cart:lines-update' };
class CartLinesUpdateEvent extends Event {
  constructor(init) { super(StandardEvents.cartLinesUpdate); Object.assign(this, init); }
  static createCartFromAjaxResponse(cart) { return { totalQuantity: cart.item_count }; }
}`;

const V = { PRESS: 101, MUG: 102, MOKA: 301, ESP: 302, GRINDER: 401, BEANS: 402 };
const OFFERS = [
  { id: 'press-mug', kind: 'gift', percent: 100, buy: { ids: [V.PRESS] }, buy_qty: 1, get: V.MUG, get_qty: 1, limit: 1 },
  { id: 'moka-espresso', kind: 'gift', percent: 50, buy: { ids: [V.MOKA] }, buy_qty: 1, get: V.ESP, get_qty: 1, limit: 1 },
  { id: 'esp-beans', kind: 'gift', percent: 100, buy: { ids: [V.ESP] }, buy_qty: 1, get: V.BEANS, get_qty: 1, limit: 1 },
];

let copies = 0;

/** A fresh page: globals the script uses, the fake cart behind fetch, then the script itself. */
async function page(shop) {
  const target = new EventTarget();
  const announced = [];
  // Discount codes: the cart's own list; BREW15 stands for a code this cart does not qualify for.
  const codes = { now: [...(shop.codes || [])], sent: [] };
  const attributes = []; // every cart attribute change the script sent
  class Element {
    constructor(dataset) { this.dataset = dataset; this.disabled = false; this.textContent = 'Add'; }
    closest(selector) {
      if (selector === '[data-bxgy-add]') return this.dataset.bxgyAdd ? this : null;
      if (selector === '[data-bxgy-code]') return this.dataset.bxgyCode ? this : null;
      if (selector === '[data-bxgy-decline]') return this.dataset.bxgyDecline ? this : null;
      if (selector === '[data-bxgy-undecline]') return this.dataset.bxgyUndecline ? this : null;
      if (selector === '[data-bxgy-codes]') return { dataset: { bxgyCodes: codes.now.join(',') } }; // as the drawer drew them
      if (selector === '.bxgy-suggest__item') return this.dataset.row || null; // a suggestion's row, with its picture
      if (selector === 'dialog') return this.dataset.panel || null; // the drawer
      return null;
    }
  }
  const codeList = () => codes.now.map((code) => ({ code, applicable: code !== 'BREW15' }));
  globalThis.Element = Element;
  globalThis.window = { Shopify: { routes: { root: '/' } }, location: { pathname: '/products/x' } };
  const clicks = []; // the script's click listeners, called with a stand-in event (a real Event's target is read-only)
  globalThis.document = {
    addEventListener: (type, fn) => (type === 'click' ? clicks.push(fn) : target.addEventListener(type, fn)),
    dispatchEvent: (event) => target.dispatchEvent(event),
    getElementById: () => ({ textContent: JSON.stringify({ offers: OFFERS, cart: shop.copy(), coupons: ['SAVE5', 'BREW10', 'BREW15'],
      declined: shop.declined || [], product: shop.product || null, fly: Boolean(shop.fly) }) }),
    createElement: (tag) => globalThis.__fakeCreate(tag),
    querySelectorAll: () => [{ dataset: { sectionId: 'cart-drawer-section' } }],
    querySelector: (selector) => (selector === 'cart-drawer-component[auto-open]' ? shop.drawer || null : shop.find?.(selector) || null),
  };
  globalThis.requestAnimationFrame = (fn) => setTimeout(fn, 0);
  globalThis.fetch = async (url, options = {}) => {
    const body = options.body ? JSON.parse(options.body) : null;
    let answer;
    if (url === '/cart.js') answer = await shop.read().then((items) => ({ ok: true, json: { items, discount_codes: codeList() } }));
    else if (url === '/cart/update.js' && body && 'discount' in body) {
      codes.sent.push(body.discount);
      codes.now = body.discount ? body.discount.split(',') : [];
      answer = { ok: true, json: { ...shop.cart(), discount_codes: codeList() } };
    } else if (url === '/cart/add.js') answer = await shop.post('add', body);
    else if (url === '/cart/update.js') {
      if (body.attributes) attributes.push(body.attributes); // cart attributes: the offers the shopper declined
      answer = await shop.post('update', { updates: body.updates || {} });
    } else throw new Error(`unexpected ${url}`);
    if (body) assert.equal(body.sections, 'cart-drawer-section', 'every write asks for the redrawn drawer');
    return { ok: answer.ok, json: async () => answer.json };
  };
  target.addEventListener('cart:lines-update', (event) => event.promise.then((r) => {
    if (r.detail.source === 'bxgy-cart') announced.push(r.detail);
  }));
  copies += 1;
  const code = bundle.replace(EVENTS_IMPORT, EVENTS_STUB)
    .replace("const FLY_MODULE = '@theme/fly-to-cart';", "const FLY_MODULE = 'data:text/javascript,export default 1';")
    + `\n// copy ${copies}`;
  await import('data:text/javascript,' + encodeURIComponent(code));

  /** What Horizon does for a shopper's change: announce at the start, resolve with the new cart. */
  async function horizon(action, { kind, lines = [], during = () => {}, error = false } = {}) {
    let resolve;
    const promise = new Promise((r) => { resolve = r; });
    target.dispatchEvent(Object.assign(new Event('cart:lines-update'), { promise, action: kind, lines }));
    during(); // the moment the shopper pressed the button, before Shopify answers
    const items = await action();
    resolve({ detail: { items, sections: {}, itemCount: items.length, source: 'cart-items', didError: error } });
  }
  const click = (variant) => clicks.forEach((fn) => fn({ target: new Element({ bxgyAdd: String(variant) }), preventDefault() {} }));
  const apply = (code) => clicks.forEach((fn) => fn({ target: new Element({ bxgyCode: code }), preventDefault() {} }));
  const press = (dataset) => clicks.forEach((fn) => fn({ target: new Element(dataset), preventDefault() {} }));
  const decline = (offer, key) => press({ bxgyDecline: offer, bxgyKey: key }); // Remove on a free line
  const undecline = (offer) => press({ bxgyUndecline: offer }); // "Add it back" in the panel
  const settle = () => new Promise((r) => setTimeout(r, 120));
  return { horizon, click, apply, press, decline, undecline, settle, announced, codes, attributes };
}

const free = (shop, offer) => shop.lines.filter((l) => giftOf(l) === offer).reduce((s, l) => s + l.quantity, 0);

test('a shopper adds a French Press: the free mug is added, the drawer is told, nothing else is sent', async () => {
  const shop = new FakeShop({ latency: 5 });
  const p = await page(shop);
  await p.horizon(() => shop.customerAdd(V.PRESS, 1));
  await p.settle();
  assert.equal(free(shop, 'press-mug'), 1);
  assert.deepEqual([shop.calls.add, shop.calls.update, shop.calls.read], [1, 0, 0]); // one request, no re-read
  assert.equal(p.announced.length, 1);
  assert.equal(p.announced[0].itemCount, 2);
});

test('a cart kept from an earlier visit is put right when the page loads, without reading it again', async () => {
  const shop = new FakeShop({ latency: 5 });
  shop.addNow([{ id: V.PRESS, quantity: 1 }]);
  await page(shop);
  await new Promise((r) => setTimeout(r, 120));
  assert.equal(free(shop, 'press-mug'), 1);
  assert.equal(shop.calls.read, 0);
});

test('removing the French Press takes the free mug away', async () => {
  const shop = new FakeShop({ latency: 5 });
  const p = await page(shop);
  await p.horizon(() => shop.customerAdd(V.PRESS, 1));
  await p.settle();
  const press = shop.lines.find((l) => l.variant_id === V.PRESS);
  await p.horizon(() => shop.customerSet(press.key, 0));
  await p.settle();
  assert.deepEqual(shop.lines, []);
});

test('the half-price button adds the item once, and the free item it earns follows', async () => {
  const shop = new FakeShop({ latency: 5 });
  const p = await page(shop);
  await p.horizon(() => shop.customerAdd(V.MOKA, 1));
  await p.settle();
  assert.equal(shop.calls.add, 0, 'a half-price item is never added by itself');
  p.click(V.ESP);
  await p.settle();
  assert.equal(shop.units(V.ESP), 1);
  assert.equal(free(shop, 'esp-beans'), 1); // the espresso beans earn the free bag
  assert.equal(shop.calls.add, 1, 'the item and the free item it earns go in one request');
  assert.equal(shop.calls.read, 0, 'and nothing is read again');
});

test('a suggestion tapped in the drawer arrives with its free gift in one request and one redraw', async () => {
  const shop = new FakeShop({ latency: 5 });
  const p = await page(shop);
  p.click(V.PRESS);
  await p.settle();
  assert.equal(shop.units(V.PRESS), 1);
  assert.equal(free(shop, 'press-mug'), 1);
  assert.deepEqual([shop.calls.add, shop.calls.update, shop.calls.read], [1, 0, 0]);
  assert.equal(p.announced.length, 1);
});

test('if the free gift is sold out, the tapped item is still added and the gift is not asked for again', async () => {
  const shop = new FakeShop({ latency: 5, stock: { [V.MUG]: 0 } });
  const p = await page(shop);
  p.click(V.PRESS);
  await p.settle();
  assert.equal(shop.units(V.PRESS), 1);
  assert.equal(shop.units(V.MUG), 0);
  assert.ok(shop.calls.add <= 3, `${shop.calls.add} adds`);
});

test('two shopper changes that cross: the cart is read again, and the result is right', async () => {
  const shop = new FakeShop({ latency: 15 });
  const p = await page(shop);
  await Promise.all([p.horizon(() => shop.customerAdd(V.PRESS, 1)), p.horizon(() => shop.customerAdd(V.GRINDER, 1))]);
  await p.settle();
  assert.equal(free(shop, 'press-mug'), 1);
  assert.ok(shop.calls.read >= 1, 'an overlapping change is not trusted');
});

test('an Apply coupon button swaps the order coupon, keeps free shipping, and redraws the drawer', async () => {
  const shop = new FakeShop({ latency: 5 });
  shop.codes = ['FREESHIP', 'SAVE5'];
  const p = await page(shop);
  p.apply('BREW10');
  await p.settle();
  assert.deepEqual(p.codes.sent, ['FREESHIP,BREW10']);
  assert.equal(p.announced.length, 1);
  assert.equal(shop.calls.add + shop.calls.update, 0, 'no cart lines change');
});

test('a coupon Shopify refuses is taken off again, and the codes are as they were', async () => {
  const shop = new FakeShop({ latency: 5 });
  shop.codes = ['SAVE5'];
  const p = await page(shop);
  p.apply('BREW15');
  await p.settle();
  assert.deepEqual(p.codes.sent, ['BREW15', 'SAVE5']);
  assert.deepEqual(p.codes.now, ['SAVE5']);
});

test('our own announcements are not taken for new cart changes', async () => {
  const shop = new FakeShop({ latency: 5 });
  const p = await page(shop);
  await p.horizon(() => shop.customerAdd(V.PRESS, 1));
  await p.settle();
  await p.settle();
  assert.equal(shop.calls.add + shop.calls.update + shop.calls.read, 1); // no loop of reads after announcing
});

test('Remove on a free mug takes it out for good: one request, and the choice is kept in the cart', async () => {
  const shop = new FakeShop({ latency: 5 });
  const p = await page(shop);
  await p.horizon(() => shop.customerAdd(V.PRESS, 1));
  await p.settle();
  const mug = shop.lines.find((l) => giftOf(l) === 'press-mug');
  p.decline('press-mug', mug.key);
  await p.settle();
  assert.equal(free(shop, 'press-mug'), 0);
  assert.deepEqual(p.attributes, [{ _bxgy_declined: 'press-mug' }]);
  assert.deepEqual([shop.calls.add, shop.calls.update], [1, 1], 'the line and the choice go in one request, and nothing is re-added');
  const press = shop.lines.find((l) => l.variant_id === V.PRESS);
  await p.horizon(() => shop.customerSet(press.key, 2)); // later changes do not bring it back
  await p.settle();
  assert.equal(free(shop, 'press-mug'), 0);
});

test('"Add it back" forgets the choice and the free mug returns', async () => {
  const shop = new FakeShop({ latency: 5 });
  const p = await page(shop);
  await p.horizon(() => shop.customerAdd(V.PRESS, 1));
  await p.settle();
  p.decline('press-mug', shop.lines.find((l) => giftOf(l) === 'press-mug').key);
  await p.settle();
  p.undecline('press-mug');
  await p.settle();
  assert.deepEqual(p.attributes, [{ _bxgy_declined: 'press-mug' }, { _bxgy_declined: '' }]);
  assert.equal(free(shop, 'press-mug'), 1);
});

test('a free item declined on an earlier page is not added when the next page loads', async () => {
  const shop = new FakeShop({ latency: 5 });
  shop.addNow([{ id: V.PRESS, quantity: 1 }]);
  shop.declined = ['press-mug']; // the cart attribute, as the page data carries it
  await page(shop);
  await new Promise((r) => setTimeout(r, 120));
  assert.equal(free(shop, 'press-mug'), 0);
  assert.equal(shop.calls.add + shop.calls.update, 0);
});

/** Horizon's cart drawer with "open on add" on: the component, and the theme-drawer around it. */
function fakeDrawer(isOpen = false) {
  const shell = { isOpen, opened: 0, closed: 0, open() { this.isOpen = true; this.opened += 1; }, close() { this.isOpen = false; this.closed += 1; } };
  const classes = new Set();
  return { shell, classes, classList: { add: (c) => classes.add(c), remove: (c) => classes.delete(c) },
    closest: (selector) => (selector === 'theme-drawer' ? shell : null) };
}

test('adding a product to an empty cart opens the drawer at once, says "Adding", then shows the cart with its free item', async () => {
  const shop = new FakeShop({ latency: 5 });
  shop.drawer = fakeDrawer();
  const p = await page(shop);
  let atThePress;
  await p.horizon(() => shop.customerAdd(V.PRESS, 1), { kind: 'add',
    during: () => { atThePress = { open: shop.drawer.shell.isOpen, adding: shop.drawer.classes.has('bxgy-adding') }; } });
  assert.deepEqual(atThePress, { open: true, adding: true }); // before Shopify answered
  await p.settle();
  assert.equal(shop.drawer.shell.opened, 1);
  assert.equal(shop.drawer.classes.has('bxgy-adding'), false);
  assert.equal(free(shop, 'press-mug'), 1); // the offer still works
});

test('the drawer is not opened twice, nor for changes that are not adds', async () => {
  const shop = new FakeShop({ latency: 5 });
  shop.drawer = fakeDrawer(true);
  const p = await page(shop);
  await p.horizon(() => shop.customerAdd(V.PRESS, 1), { kind: 'add' });
  shop.drawer.shell.isOpen = false;
  const press = shop.lines.find((l) => l.variant_id === V.PRESS);
  await p.horizon(() => shop.customerSet(press.key, 2), { kind: 'change' });
  await p.settle();
  assert.equal(shop.drawer.shell.opened, 0);
});

test('an add Shopify refuses on an empty cart closes the drawer again, so the product page can say why', async () => {
  const shop = new FakeShop({ latency: 5 });
  shop.drawer = fakeDrawer();
  const p = await page(shop);
  await p.horizon(async () => [], { kind: 'add', error: true });
  await p.settle();
  assert.deepEqual([shop.drawer.shell.opened, shop.drawer.shell.closed, shop.drawer.classes.size], [1, 1, 0]);
});

/** A stand-in DOM element: children, and the class list and style the script touches. */
class FakeNode {
  constructor(tag) {
    this.tag = tag; this.children = []; this.parent = null; this.offsetWidth = 0;
    const names = new Set();
    this.classes = names;
    this.classList = { add: (c) => names.add(c), remove: (c) => names.delete(c), contains: (c) => names.has(c), list: [] };
    this.style = { props: {}, setProperty(k, v) { this.props[k] = v; } };
  }
  append(...nodes) { nodes.forEach((n) => { n.parent = this; this.children.push(n); }); }
}

test('a drawer Add: the row pulses while Shopify works, then the new lines drop in and the heading bounces', async () => {
  const shop = new FakeShop({ latency: 20 });
  const suggestion = new FakeNode('li');
  suggestion.querySelector = () => null;
  const heading = new FakeNode('h2');
  const landed = {}; // the cart lines the redraw drew, by key
  const scrolled = [];
  shop.find = (selector) => {
    if (selector === 'cart-drawer-component #cart-drawer-heading') return heading;
    const key = (selector.match(/data-key="([^"]+)"/) || [])[1];
    if (!key) return null;
    landed[key] ||= Object.assign(new FakeNode('tr'), { scrollIntoView: (o) => scrolled.push(o) });
    return landed[key];
  };
  const p = await page(shop);
  p.press({ bxgyAdd: String(V.PRESS), row: suggestion });
  await new Promise((r) => setTimeout(r, 5));
  assert.equal(suggestion.classes.has('bxgy-suggest__item--adding'), true); // while Shopify works
  await p.settle();
  assert.equal(suggestion.classes.has('bxgy-suggest__item--adding'), false);
  const lines = Object.values(landed);
  assert.equal(lines.length, 2); // the French Press and its free mug
  assert.ok(lines.every((line) => line.classes.has('bxgy-just-added')));
  assert.equal(heading.classes.has('bxgy-bump'), true);
  assert.deepEqual(scrolled, [{ behavior: 'smooth', block: 'nearest' }]); // just enough to show the first new line
  assert.equal(shop.calls.add, 1); // still one request
});

test('Add on a drawer suggestion flies its picture to the cart heading while the one request runs', async () => {
  const shop = new FakeShop({ latency: 20 });
  shop.fly = true;
  globalThis.__fakeCreate = (tag) => Object.assign(new FakeNode(tag), {
    classList: { list: [], add(c) { this.list.push(c); } }, style: { props: {}, setProperty(k, v) { this.props[k] = v; } } });
  const picture = { src: 'https://cdn.example/grinder.png', currentSrc: '' };
  const heading = { id: 'cart-drawer-heading' };
  const panel = new FakeNode('dialog');
  panel.querySelector = (selector) => (selector === '#cart-drawer-heading' ? heading : null);
  const row = Object.assign(new FakeNode('li'), { querySelector: (selector) => (selector === 'img' ? picture : null) });
  const p = await page(shop);
  p.press({ bxgyAdd: String(V.PRESS), row, panel });
  await new Promise((r) => setTimeout(r, 5)); // the picture is flying; Shopify has not answered yet
  const fly = panel.children.find((c) => c.tag === 'fly-to-cart');
  assert.ok(fly, 'the flying picture is in the drawer');
  assert.deepEqual([fly.source, fly.destination, fly.classList.list], [picture, heading, ['fly-to-cart--main']]);
  assert.equal(fly.style.props['background-image'], 'url(https://cdn.example/grinder.png)');
  await p.settle();
  assert.equal(free(shop, 'press-mug'), 1); // the item and its free gift arrived
  assert.equal(shop.calls.add, 1); // still one request
});
