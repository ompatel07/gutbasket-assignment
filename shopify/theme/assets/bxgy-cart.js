/**
 * Daily Brew: free items for Buy X Get Y offers in Horizon's cart drawer.
 *
 * Shopify applies a Buy X Get Y discount only when the "get" item is already in the cart, so a customer
 * who buys a French Press but never adds the mug never gets the free mug. This adds a FREE item by itself
 * when the cart qualifies, and takes it out again when the cart no longer does: gifts, and the free unit of
 * "buy N, get M free" offers. A half-price item is never added for the customer: the drawer shows a
 * one-click button for it (snippets/bxgy-progress.liquid).
 *
 * Speed rules (a cart change takes Shopify about 0.85 s, mostly working out all the offers, so the number of
 * requests in a row is what the shopper feels):
 *   - It decides from the cart the theme already received with its own update: no extra fetch.
 *   - An Add, on the product page or in the drawer, sends the item and the free items it earns together.
 *   - Every request asks Shopify for the redrawn cart at the same time (Section Rendering API), and the
 *     redrawn drawer carries the cart as JSON, so nothing reads the cart again afterwards.
 *   - One sync at a time, always from the newest cart: rapid taps cannot add a gift twice.
 *   - It never blocks the drawer: it runs after the theme's own update has finished.
 *
 * The rules and the queue are in bxgy-core.js (tested in Node); this file connects them to the page.
 * The offers come from snippets/bxgy-data.liquid, generated from shopify/catalog.py.
 */
import { CartLinesUpdateEvent, StandardEvents } from '@shopify/events';
import { cartInHtml, codesAfter, createSyncer, formItem, formatMoney, giftOf, merge, plan, preview, readCart, refusedCode, withAdded } from './bxgy-core.js'; // theme.py puts bxgy-core.js here on upload

const SOURCE = 'bxgy-cart';
const data = JSON.parse(document.getElementById('bxgy-data')?.textContent || '{}');
let known = Array.isArray(data.cart) ? data.cart : []; // the latest cart lines seen, for the item count
let announcing = false; // true while we tell the theme about our own change: that is not a new change

/** /cart/add.js and so on, under the store's locale root (/en-in/ and so on). */
function route(name) {
  return `${window.Shopify?.routes?.root || '/'}cart/${name}.js`;
}

/** Every cart section on this page (the drawer, and the cart page's own list when it is open). */
function sectionIds() {
  const ids = [...document.querySelectorAll('cart-items-component[data-section-id]')].map((el) => el.dataset.sectionId);
  return [...new Set(ids)].join(',') || 'cart-drawer-section';
}

async function post(name, body) {
  const response = await fetch(route(name), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify({ ...body, sections: sectionIds(), sections_url: window.location.pathname }),
  });
  return { ok: response.ok, json: await response.json() };
}

async function read() {
  const response = await fetch(`${window.Shopify?.routes?.root || '/'}cart.js`, { headers: { Accept: 'application/json' } });
  return (await response.json()).items;
}

/** Tells the theme about the change, the same way its own components do: it redraws the cart from the
 * returned HTML (or fetches it, when there is none) and updates the cart bubble. */
function announce(json, lines) {
  const fullCart = json && Array.isArray(json.items) && 'item_count' in json ? json : null;
  known = lines;
  const itemCount = fullCart ? fullCart.item_count : lines.reduce((sum, line) => sum + line.quantity, 0);
  announcing = true; // dispatchEvent runs the listeners right away, our own one included
  try {
    document.dispatchEvent(
      new CartLinesUpdateEvent({
        action: 'update',
        context: 'cart',
        lines: [],
        promise: Promise.resolve({
          cart: fullCart ? CartLinesUpdateEvent.createCartFromAjaxResponse(fullCart) : null,
          detail: { sections: json?.sections, items: lines, itemCount, source: SOURCE, didError: false },
        }),
      })
    );
  } finally {
    announcing = false;
  }
}

/** The strip above the cart lines says "updating" while a free item is on its way (the redraw replaces it). */
function showBusy() {
  const strip = document.querySelector('[data-bxgy-strip]');
  if (!strip) return;
  strip.classList.add('bxgy-strip--busy');
  strip.textContent = 'Updating your free items…';
}

// Free gifts and the free units of "buy N, get M free" offers. Half-price offers stay in the data for the
// drawer but the rules never add them.
const offers = (data.offers || []).filter((offer) => offer.kind === 'gift' || offer.kind === 'same');

// Offers whose free item the shopper removed. Kept in the cart itself (the _bxgy_declined attribute), so the
// choice holds on every page and the drawer's Liquid can offer "Add it back".
const declined = new Set((Array.isArray(data.declined) ? data.declined : []).filter(Boolean));
const declinedValue = () => [...declined].sort().join(',');

const syncer = createSyncer({
  offers,
  post: (name, body) => {
    showBusy();
    return post(name, body);
  },
  read,
  announce,
  onError: (error) => console.error('bxgy-cart', error),
  declined,
});

/** A tapped button shows at once that it is working, and cannot be tapped twice. */
function press(button, label) {
  button.disabled = true;
  button.dataset.bxgyLabel = button.textContent;
  button.textContent = label;
}

function release(button) {
  button.disabled = false;
  if (button.dataset.bxgyLabel) button.textContent = button.dataset.bxgyLabel;
}

/** The cart that came back inside a redrawn drawer (snippets/bxgy-cart-json.liquid), or null. */
function cartFrom(answer) {
  for (const html of Object.values(answer?.sections || {})) {
    const cart = cartInHtml(html);
    if (cart) return cart;
  }
  return null;
}

/** An item and the free items it earns, in ONE request. If Shopify refuses that (a free item sold out), the
 * item goes alone; a refusal of the item itself is then shown as usual. */
async function addWithFree(item, free) {
  const answer = await post('add', { items: [item, ...free] });
  return answer.ok || !free.length ? answer : post('add', { items: [item] });
}

// Horizon's product form asks these first (theme.py makes two small edits to assets/product-form.js). Before
// this script has loaded, or when it answers null, the form does exactly what Horizon wrote.
// bxgyAdd: when an Add earns free items, the product and its free items go in the same request, so the drawer
// is drawn once, already right. Before, it was the add, a read of the cart, then a second add for the gift.
// Null (the theme sends it) when nothing free is earned, the form has fields we do not send, the product's
// prices are not on this page, or another cart change is on its way (the cart on the page may be out of date).
window.bxgyAdd = (formData) => {
  const item = formItem([...formData.entries()]);
  const price = item ? data.product?.variants?.[item.id]?.price : undefined;
  if (!item || !Number.isInteger(price) || !syncer.quiet(1)) return null; // 1: this Add, begun by the listener below
  const line = { variant_id: item.id, product_type: data.product.type || '', original_price: price };
  const earned = plan(withAdded(known, line, item.quantity), offers, syncer.skipped());
  if (Object.keys(earned.update).length || !earned.add.length) return null;
  if (pendingAdd) pendingAdd.free = earned.add; // the free items show in the drawer at once too, with the product
  return addWithFree(item, earned.add).then((answer) => answer.json);
};

// bxgyCartFrom: the cart from the redrawn drawer, so the theme does not send a second request to read it.
window.bxgyCartFrom = (answer) => {
  const cart = cartFrom(answer);
  return cart ? Promise.resolve(cart) : null;
};

// The theme announces a cart change when its request starts and resolves it with the new cart.
document.addEventListener(StandardEvents.cartLinesUpdate, (event) => {
  if (announcing || !event.promise) return;
  const ticket = syncer.begin();
  event.promise.then(
    (result) => {
      syncer.finish();
      const detail = result?.detail;
      if (!detail || detail.didError || !Array.isArray(detail.items)) return;
      known = detail.items;
      syncer.schedule(detail.items, ticket);
    },
    () => syncer.finish()
  );
});

// A product added anywhere on the page: the drawer slides in at once, before Shopify answers, not after the
// round trip. Horizon opens it at once only when the cart already has items; an empty cart waits for the
// answer, so here it opens too. The new line is drawn in it at once (drawProductAdd, below); when it cannot
// be drawn exactly, the drawer says "Adding to your cart..." (CSS) until the new cart is drawn, as before.
document.addEventListener(StandardEvents.cartLinesUpdate, (event) => {
  if (announcing || event.action !== 'add') return;
  const drawer = document.querySelector('cart-drawer-component[auto-open]'); // the theme setting is on
  const shell = drawer ? drawer.closest('theme-drawer') : null;
  if (!shell) return;
  if (event.target instanceof Element && event.target.closest('dialog:modal')) return; // quick add: Horizon opens it after that window closes
  const wasOpen = shell.isOpen;
  const wasEmpty = known.length === 0;
  if (!wasOpen) shell.open();
  const pending = { free: [] };
  pendingAdd = pending;
  queueMicrotask(() => { // after Horizon's form has called bxgyAdd, before the browser paints
    if (pendingAdd === pending) pendingAdd = null;
    let drawn = null;
    try {
      drawn = drawProductAdd(event, pending.free);
    } catch (error) {
      console.error('bxgy-cart', error); // drawing early is a nicety: the Add itself goes on as usual
    }
    if (!drawn && wasOpen) return; // nothing to show early: Horizon redraws the open drawer as usual
    if (!drawn) drawer.classList.add('bxgy-adding');
    const done = (result) => {
      const failed = Boolean(result?.detail?.didError);
      if (drawn) failed ? drawn.undo() : drawn.settle();
      if (failed && wasEmpty && !wasOpen) shell.close(); // nothing was added: back to the product and its message
      requestAnimationFrame(() => requestAnimationFrame(() => drawer.classList.remove('bxgy-adding'))); // after the redraw
    };
    if (event.promise) event.promise.then(done, () => done({ detail: { didError: true } }));
    else done();
  });
});

const FLY_MODULE = '@theme/fly-to-cart'; // Horizon's own animation, in the theme's import map

/** The product page's "fly to cart" animation, from a drawer suggestion's picture up to the cart heading.
 * Shopify needs about a second for the add (one request, the item and its free gift together); the picture
 * flies during that time. Loaded on demand: if the module is missing, there is no animation, and nothing else
 * changes. Off when the theme's "add to cart animation" setting is off. */
async function flyIntoCart(button) {
  if (!data.fly) return;
  const picture = button.closest('.bxgy-suggest__item')?.querySelector('img');
  const panel = button.closest('dialog'); // inside the drawer: a modal drawer sits above the rest of the page
  const target = panel?.querySelector('#cart-drawer-heading') || panel?.querySelector('.theme-drawer__header');
  if (!picture || !panel || !target) return;
  try {
    await import(FLY_MODULE);
  } catch {
    return;
  }
  const fly = document.createElement('fly-to-cart');
  fly.classList.add('fly-to-cart--main');
  fly.style.setProperty('background-image', `url(${picture.currentSrc || picture.src})`);
  fly.style.setProperty('--start-opacity', '0');
  fly.source = picture;
  fly.destination = target;
  panel.append(fly);
}

/** Restarts a one-time CSS animation on an element (removing the class and adding it back in the same frame
 * would not replay it). */
function replay(element, name) {
  element.classList.remove(name);
  void element.offsetWidth; // a layout read in between makes the browser start the animation again
  element.classList.add(name);
}

/** After a drawer Add, once the redraw is in: the new lines (the item and its free gift) drop in with a soft
 * glow, the drawer scrolls just enough to show them, and the cart heading bounces once. It looks for up to
 * 20 frames, since the theme's redraw can land a frame or two later. */
function showAdded(items, tries = 20) {
  const keys = items.map((item) => item.key).filter(Boolean);
  if (!keys.length) return;
  requestAnimationFrame(() => {
    const escape = (key) => (globalThis.CSS?.escape ? CSS.escape(key) : key);
    const lines = keys.map((key) => document.querySelector(`cart-drawer-component tr[data-key="${escape(key)}"]`)).filter(Boolean);
    if (!lines.length) {
      if (tries > 1) showAdded(items, tries - 1);
      return;
    }
    lines.forEach((line) => replay(line, 'bxgy-just-added'));
    const still = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    lines[0].scrollIntoView?.({ behavior: still ? 'auto' : 'smooth', block: 'nearest' });
    const heading = document.querySelector('cart-drawer-component #cart-drawer-heading');
    if (heading) replay(heading, 'bxgy-bump');
  });
}

// ---- Instant lines: an Add shows in the drawer at once, before Shopify answers (as gutbasket.com does) -----
// Shopify needs about a second for a cart change. So the moment Add is pressed, the drawer draws the new line
// (and the free items it earns) in Horizon's own markup and classes, with the new count and total, from what
// the page already knows. Shopify's answer is then drawn over it by Horizon, as before: the drawn lines are
// inside the part Horizon redraws, so they are replaced, never added twice. If Shopify refuses, they go again.
const instant = data.instant || {};
let shownCart = null; // the cart as drawn early, until Shopify's answer is drawn in its place

/** The cart the drawer shows now, from its JSON (snippets/bxgy-cart-json.liquid); an empty cart for an empty
 * drawer; null when it cannot be told (then nothing is drawn early). */
function drawerCart() {
  const inner = document.querySelector('cart-drawer-component .cart-drawer__inner');
  if (!inner) return null;
  const json = inner.querySelector('script[data-bxgy-cart]');
  if (json) return readCart(json.textContent);
  return inner.classList.contains('cart-drawer--empty') ? { items: [], item_count: 0, total_price: 0, total_discount: 0 } : null;
}

/** A line of the drawer, by its key. */
function rowByKey(key) {
  return [...document.querySelectorAll('cart-drawer-component tr.cart-items__table-row')].find((row) => row.dataset.key === key) || null;
}

/** Name, link, picture and options of a line already in the drawer. */
function fromRow(row) {
  const link = row.querySelector('.cart-items__title');
  const picture = row.querySelector('.cart-items__media-image');
  const options = [...row.querySelectorAll('.cart-items__variant')].map((option) => [
    (option.querySelector('dt')?.textContent || '').replace(':', '').trim(),
    (option.querySelector('dd')?.textContent || '').replace(/,\s*$/, '').trim(),
  ]);
  return { title: (link?.textContent || '').trim(), url: link?.getAttribute('href') || '', image: picture?.getAttribute('src') || '', options };
}

/** What the drawer shows for a variant ({title, url, image, options, price, compare}; prices in cents before
 * discounts): the product page's own data, the shop's list (data.instant.products: free and half-price items,
 * suggestions), a line of the same item already in the drawer, or what the button's row shows. */
function details(id, fallback = null) {
  const variant = data.product?.variants?.[id];
  if (variant) {
    return { title: data.product.title, url: variant.url, image: variant.image, options: variant.options || [],
      price: variant.price, compare: variant.compare };
  }
  const listed = instant.products?.[id];
  if (listed) return { ...listed, url: `${window.Shopify?.routes?.root || '/'}products/${listed.handle}?variant=${id}` };
  const row = [...document.querySelectorAll('cart-drawer-component tr.cart-items__table-row')]
    .find((line) => (line.dataset.key || '').startsWith(`${id}:`));
  const line = (shownCart || drawerCart())?.items.find((l) => l.variant_id === id);
  if (row) return { ...fromRow(row), price: line?.original_price, compare: null };
  return fallback;
}

/** An element with a class and, if given, its text (always text, never HTML). */
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

/** One of the theme's own icons (from Horizon's files, through snippets/bxgy-data.liquid). */
function icon(name, className = 'svg-wrapper') {
  const wrapper = el('span', className);
  wrapper.innerHTML = instant.icons?.[name] || '';
  return wrapper;
}

/** A price as Horizon writes it in a line: <text-component value="$13.99"><bdi>$13.99</bdi></text-component>. */
function priceTag(cents, className, format = instant.money_lines) {
  const text = formatMoney(cents, format);
  const tag = el('text-component', className);
  tag.setAttribute('value', text);
  tag.append(el('bdi', '', text));
  return tag;
}

/** The price per unit under a line's name, as Horizon writes it: the price alone, or the sale price with the
 * regular one struck through (after a discount, or under a compare-at price). */
function unitPrices(unit, original, compare) {
  const labels = instant.labels || {};
  const was = compare > original ? compare : unit !== original && Number.isInteger(original) ? original : null;
  const box = el('div');
  const now = el('span');
  now.append(el('bdi', '', formatMoney(unit, instant.money)));
  // The spaces between the parts are Horizon's too: they show between the price and the struck-out one.
  box.append(el('span', 'visually-hidden', was === null ? labels.price || 'Price' : labels.sale || 'Sale price'), ' ', now);
  if (was !== null) {
    const struck = el('s', 'compare-at-price');
    struck.append(el('bdi', '', formatMoney(was, instant.money)));
    box.append(' ', el('span', 'visually-hidden', labels.regular || 'Regular price'), ' ', struck);
  }
  return box;
}

/** The strip above the lines (snippets/bxgy-strip.liquid), for a cart: the free items and the savings. */
function stripText(cart) {
  const free = cart.items.filter((line) => giftOf(line)).reduce((sum, line) => sum + line.quantity, 0);
  const saved = cart.total_discount > 0 ? ` · you save ${formatMoney(cart.total_discount, instant.money)}` : '';
  const arrow = el('span', '', ' ↓');
  arrow.setAttribute('aria-hidden', 'true');
  return [`${free > 0 ? `${free} free item${free > 1 ? 's' : ''} added for you` : 'Free gifts and coupons'}${saved} `, arrow];
}

/** The names of the offers that lower a line's price, listed under it as Horizon does. */
function offerNames(titles) {
  const list = el('ul', 'list-unstyled');
  list.setAttribute('role', 'list');
  titles.forEach((title) => {
    const item = el('li');
    item.append(el('bdi', '', title));
    list.append(item);
  });
  return list;
}

/** A line in the drawer before Shopify has made it: the markup and classes of Horizon's cart line
 * (snippets/cart-products.liquid), so it looks the same. Its buttons do nothing until the real line comes. */
function instantRow(line, info) {
  const labels = instant.labels || {};
  const row = el('tr', 'cart-items__table-row cart-items__table-row--full-width-variants bxgy-instant-line');
  row.setAttribute('role', 'row');
  row.dataset.key = line.key;
  row.dataset.bxgyInstant = '';

  const media = el('td', 'cart-items__media');
  const mediaLink = el('a', 'cart-items__media-container');
  mediaLink.href = info.url || '#';
  mediaLink.style.setProperty('--ratio', '1');
  if (info.image) {
    const picture = el('img', 'cart-items__media-image');
    Object.assign(picture, { src: info.image, alt: info.title, width: 250, height: 250 });
    mediaLink.append(picture);
  }
  media.append(mediaLink);

  const about = el('td', 'cart-items__details cart-primary-typography');
  const productInfo = el('div', 'cart-items__product-info');
  const titleRow = el('div', 'cart-items__title-row');
  const title = el('a', 'cart-items__title', info.title);
  title.href = info.url || '#';
  titleRow.append(title);
  productInfo.append(titleRow);
  const variants = el('div', 'cart-items__variants-wrapper');
  const options = info.options || [];
  if (options.length) {
    const list = el('dl', 'cart-items__variants');
    options.forEach(([name, value], i) => {
      const option = el('div', 'cart-items__variant');
      option.append(el('dt', 'visually-hidden', `${name}:`), el('dd', '', i < options.length - 1 ? `${value}, ` : value));
      list.append(option);
    });
    variants.append(list);
  }
  if (line.gift) variants.append(el('p', 'bxgy-gift-label', 'Free with your order')); // as cart-products.liquid says it
  if (line.names.length) variants.append(offerNames(line.names));
  const unitWrapper = el('div', 'cart-items__unit-price-wrapper');
  unitWrapper.append(unitPrices(line.unit, line.original ?? info.price, info.compare));
  about.append(productInfo, variants, unitWrapper);

  const quantity = el('td', 'cart-items__quantity');
  const controls = el('div', 'cart-items__quantity-controls');
  const selectorWrapper = el('div', 'quantity-selector-wrapper');
  const selector = el('div', 'quantity-selector cart-primary-typography');
  const minus = el('button', 'button quantity-minus button-unstyled');
  minus.type = 'button';
  minus.disabled = line.quantity <= 1; // as Horizon draws it at the smallest quantity
  minus.append(el('span', 'visually-hidden', labels.minus || 'Decrease quantity'), icon('minus', 'svg-wrapper icon-plus'));
  const input = el('input');
  Object.assign(input, { type: 'number', value: String(line.quantity), readOnly: true, tabIndex: -1 });
  input.setAttribute('aria-label', labels.quantity || 'Quantity');
  const plus = el('button', 'button quantity-plus button-unstyled');
  plus.type = 'button';
  plus.append(el('span', 'visually-hidden', labels.plus || 'Increase quantity'), icon('plus', 'svg-wrapper icon-plus'));
  selector.append(minus, input, plus);
  selectorWrapper.append(selector);
  let quantityControl = selectorWrapper;
  if (line.gift) { // a free item's quantity is locked, as in the real line
    quantityControl = el('div', 'bxgy-locked');
    quantityControl.setAttribute('inert', '');
    quantityControl.append(selectorWrapper);
  }
  const remove = el('button', 'button cart-items__remove');
  remove.type = 'button';
  remove.tabIndex = -1;
  const bin = icon('remove'); // in the real line the bin icon sits straight in the button, with no wrapper
  remove.append(...bin.childNodes, el('span', 'bxgy-remove-text', labels.remove || 'Remove'));
  controls.append(quantityControl, remove);
  quantity.append(controls);

  const error = el('td', 'cart-items__error hidden'); // Horizon's place for an error under the line, hidden
  const price = el('td', 'cart-items__price cart-secondary-typography');
  price.append(priceTag(line.line_price));
  row.append(media, about, quantity, error, price);
  return row;
}

/** A line already in the drawer that changes (preview's `grown`): its quantity and price; when its price per
 * unit changes (a "second one half price" moved to it), that price; when its offers change, their names.
 * Gives back the steps to set it back. */
function growRow(row, line, before) {
  const steps = [];
  const input = row.querySelector('input[name="updates[]"], input[type="number"]');
  if (input) steps.push(swapValue(input, String(line.quantity)));
  const tag = row.querySelector('.cart-items__price text-component');
  if (tag) steps.push(swapPrice(tag, line.line_price, instant.money_lines));
  const unitBox = row.querySelector('.cart-items__unit-price-wrapper');
  const wasUnit = before && before.quantity ? Math.round(before.final_line_price / before.quantity) : line.unit;
  if (unitBox && line.unit !== wasUnit) {
    const compare = data.product?.variants?.[line.id]?.compare ?? instant.products?.[line.id]?.compare ?? null;
    steps.push(swapChildren(unitBox, [unitPrices(line.unit, line.original, compare)]));
  }
  const variants = row.querySelector('.cart-items__variants-wrapper');
  if (variants && line.names.join('\n') !== (before?.discounts || []).join('\n')) {
    const kept = [...variants.children].filter((child) => !child.matches('ul.list-unstyled'));
    steps.push(swapChildren(variants, line.names.length ? [...kept, offerNames(line.names)] : kept));
  }
  return steps;
}

/** An empty drawer, made to look like a drawer with lines: the title and count, a table for the lines, and the
 * total with Check out. Horizon's own empty content stays in the page, hidden, so its redraw works as usual. */
function openEmptyDrawer(inner, undo) {
  const labels = instant.labels || {};
  const header = inner.querySelector('.theme-drawer__header');
  const title = el('h2', 'theme-drawer__title h4', labels.cart || 'Cart');
  title.dataset.bxgyInstant = '';
  const badge = el('span', 'theme-drawer__badge', '0');
  badge.setAttribute('aria-hidden', 'true');
  badge.setAttribute('data-maintain-ratio', '');
  const count = el('span', 'visually-hidden');
  count.dataset.bxgyCount = '';
  title.append(' ', badge, ' ', count);
  header?.prepend(title);

  const block = el('div', 'cart-items-component bxgy-instant-cart');
  block.dataset.bxgyInstant = '';
  const content = el('div', 'cart-drawer__content');
  const items = el('div', 'cart-drawer__items');
  const wrapper = el('div', 'cart-items__wrapper');
  const form = el('div', 'cart-form');
  const list = el('div', 'cart-items spacing-style');
  const table = el('table', 'cart-items__table');
  const body = el('tbody');
  table.append(body);
  list.append(table);
  form.append(list);
  wrapper.append(form);
  const strip = el('a', 'bxgy-strip'); // the strip above the lines, as the drawer with lines has it
  strip.href = '#bxgy-panel';
  strip.dataset.bxgyStrip = '';
  items.append(strip, wrapper);
  const summary = el('div', 'cart-drawer__summary');
  const totals = el('div', 'cart-totals');
  totals.append(el('div', 'cart-totals__original-container cart-primary-typography'));
  if (instant.discount_on) { // the "Discount" row, closed, as Horizon draws it
    const discount = el('div', 'cart-actions');
    const box = el('div', 'cart-discount');
    const details = el('details');
    const head = el('summary', 'cart-discount__summary');
    head.append(el('span', 'cart-discount__label cart-primary-typography', labels.discount || 'Discount'), icon('plus', 'cart-totals__icon'));
    details.append(head);
    box.append(details);
    discount.append(box);
    totals.append(discount);
  }
  const container = el('div', `cart-totals__container${instant.installments ? ' cart-totals__container--has-installments' : ''}`);
  const total = el('span', 'cart-totals__item cart-totals__total');
  const totalTag = priceTag(0, 'cart-totals__total-value cart-secondary-typography', instant.money_total);
  totalTag.dataset.bxgyTotal = '';
  total.append(el('span', 'cart-totals__total-label cart-primary-typography', labels.total || 'Estimated total'), totalTag);
  container.append(total);
  if (instant.installments) container.append(el('span', 'cart-totals__item cart-totals__installments')); // Shopify fills it
  if (instant.tax) {
    const note = el('div', 'cart-totals__item cart-totals__tax-note cart-primary-typography');
    note.append(el('small', '', instant.tax));
    container.append(note);
  }
  totals.append(container);
  const actions = el('div', 'cart__ctas');
  const checkout = el('button', 'cart__checkout-button button');
  checkout.type = 'button'; // looks as it will; does nothing (CSS) until Shopify's answer is drawn, a moment later
  checkout.append(el('span', 'button-text', labels.checkout || 'Check out'));
  actions.append(checkout);
  summary.append(totals, actions);
  content.append(items, summary);
  block.append(content);
  inner.append(block);
  inner.classList.add('bxgy-instant-open');
  inner.classList.remove('cart-drawer--empty');
  undo.push(() => {
    title.remove();
    block.remove();
    inner.classList.remove('bxgy-instant-open');
    inner.classList.add('cart-drawer--empty');
  });
  return body;
}

// Each change below gives back how to set it back. Setting back happens only while the element still shows
// what was drawn: if Shopify's answer to another Add was drawn there in the meantime, that answer stays.

/** An element's text. */
function swapText(node, text) {
  const before = node.textContent;
  node.textContent = text;
  return () => {
    if (node.textContent === text) node.textContent = before;
  };
}

/** An element's children (kept ones may be among them). */
function swapChildren(node, children) {
  const before = [...node.childNodes];
  node.replaceChildren(...children);
  const drawn = node.textContent;
  return () => {
    if (node.textContent === drawn) node.replaceChildren(...before);
  };
}

/** A quantity box's number. */
function swapValue(input, value) {
  const before = input.value;
  input.value = value;
  return () => {
    if (input.value === value) input.value = before;
  };
}

/** A price tag (text-component) to a new amount. */
function swapPrice(tag, cents, format) {
  const text = formatMoney(cents, format);
  const before = [tag.getAttribute('value'), tag.innerHTML];
  tag.setAttribute('value', text);
  tag.replaceChildren(el('bdi', '', text));
  return () => {
    if (tag.getAttribute('value') !== text) return;
    tag.setAttribute('value', before[0] ?? '');
    tag.innerHTML = before[1];
  };
}

/** The number on the header's cart icon (Horizon's own cart-icon element draws it), from `before` items. */
function swapBubble(count, before) {
  const bubble = document.querySelector('cart-icon');
  if (typeof bubble?.renderCartBubble !== 'function') return () => {};
  bubble.renderCartBubble(count, false);
  return () => {
    if (bubble.currentCartCount === count) bubble.renderCartBubble(before, false);
  };
}

/** The price of a variant before discounts, from the page (product data, the shop's list), if it is there. */
function listedPrice(id) {
  const price = data.product?.variants?.[id]?.price ?? instant.products?.[id]?.price;
  return Number.isInteger(price) ? price : undefined;
}

/** Puts the new rows where Shopify will put the lines: in the order of the previewed cart, each one just
 * above the line that follows it (an existing row, or a new one already placed), else at the bottom. */
function placeRows(body, order, rows) {
  for (let i = order.length - 1; i >= 0; i -= 1) {
    const row = rows.get(order[i]);
    if (!row) continue;
    let next = null;
    for (let j = i + 1; j < order.length && !next; j += 1) next = rows.get(order[j]) || rowByKey(order[j]);
    if (next?.parentNode) next.before(row);
    else body.append(row);
  }
}

/**
 * Draws `items` (preview's items: [{id, quantity, gift, unit, original}]) into the drawer at once. Returns
 * {undo, settle}: undo takes it all out again (Shopify refused), settle tidies up after Shopify's answer was
 * drawn. Null when it cannot be drawn exactly (no drawer, a line not found, or an item the page knows nothing
 * about): then the drawer waits for Shopify, as before.
 */
function drawInstant(items, fallback = null) {
  const inner = document.querySelector('cart-drawer-component .cart-drawer__inner');
  const base = shownCart || drawerCart();
  if (!inner || !base || !items.length || !instant.money) return null;
  const view = preview(base, items, data.offers || []);
  const infos = view.fresh.map((line) => details(line.id, line.gift ? null : fallback));
  if (infos.some((info) => !info || !info.title)) return null;
  const grownRows = view.grown.map((line) => rowByKey(line.key));
  if (grownRows.some((row) => !row)) return null;
  const undo = [];
  const takeBack = () => undo.splice(0).reverse().forEach((step) => step());
  const rows = new Map(); // the new rows, by line key
  try {
    let body = inner.querySelector('cart-items-component tbody, .bxgy-instant-cart tbody');
    if (!body && view.fresh.length) {
      if (!inner.classList.contains('cart-drawer--empty')) return null;
      body = openEmptyDrawer(inner, undo);
    }
    const still = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    view.fresh.forEach((line, i) => rows.set(line.key, instantRow(line, infos[i])));
    if (!still) rows.forEach((row) => row.classList.add('adding')); // Horizon's own animation for a new line
    if (body) placeRows(body, view.cart.items.map((line) => line.key), rows);
    // Horizon's redraw can turn a drawn row into the real one in place (it matches rows by position when they
    // have no id): that row has lost data-bxgy-instant and stays.
    undo.push(() => rows.forEach((row) => row.hasAttribute('data-bxgy-instant') && row.remove()));
    view.grown.forEach((line, i) => undo.push(...growRow(grownRows[i], line, base.items.find((l) => l.key === line.key))));
    const badge = inner.querySelector('.theme-drawer__badge');
    if (badge) undo.push(swapText(badge, String(view.cart.item_count)));
    const strip = inner.querySelector('[data-bxgy-strip]');
    if (strip) undo.push(swapChildren(strip, stripText(view.cart)));
    const said = inner.querySelector('[data-bxgy-count]'); // "Total items in cart: 3", for screen readers
    if (said) undo.push(swapText(said, `${instant.labels?.count || 'Total items in cart'}: ${view.cart.item_count}`));
    const total = inner.querySelector('text-component[ref="cartTotal"], [data-bxgy-total]');
    if (total) undo.push(swapPrice(total, view.cart.total_price, instant.money_total));
    undo.push(swapBubble(view.cart.item_count, base.item_count));
  } catch (error) {
    takeBack(); // half drawn is worse than not drawn: the drawer waits for Shopify as before
    console.error('bxgy-cart', error);
    return null;
  }
  shownCart = view.cart;

  const drawn = [...inner.querySelectorAll('[data-bxgy-instant]')];
  const firstRow = view.fresh.length ? rows.get(view.fresh[0].key) : grownRows[0];
  return {
    /** For an Add from inside the drawer: the drawer scrolls just enough to show the new line, and the cart
     * heading bounces once (what showAdded does after a redraw, here at once). */
    reveal() {
      const still = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
      firstRow?.scrollIntoView?.({ behavior: still ? 'auto' : 'smooth', block: 'nearest' });
      const heading = inner.querySelector('.theme-drawer__title');
      if (heading) replay(heading, 'bxgy-bump');
    },
    undo() {
      takeBack();
      shownCart = null;
    },
    settle() {
      // Horizon's redraw replaced the drawn lines. Its "new line" animation would play a second time on the
      // real lines, so it is off for that moment; anything drawn early that is somehow still there goes.
      shownCart = null;
      const drawer = inner.closest('cart-drawer-component');
      drawer?.classList.add('bxgy-settling');
      setTimeout(() => {
        // Horizon removes "adding" when its animation ends, which did not run: remove it first, or the
        // animation would start the moment it is allowed again.
        inner.querySelectorAll('.cart-items__table-row.adding').forEach((row) => row.classList.remove('adding'));
        drawer?.classList.remove('bxgy-settling');
        drawn.forEach((node) => node.isConnected && node.hasAttribute('data-bxgy-instant') && node.remove());
        if (!inner.querySelector('[data-bxgy-instant]')) inner.classList.remove('bxgy-instant-open');
      }, 1500);
    },
  };
}

/** The free items sent with an Add, as preview items: free, at their price before discounts. */
const freeItems = (free) => free.map((f) => ({ id: f.id, quantity: f.quantity, gift: giftOf(f), unit: 0, original: listedPrice(f.id) }));

/** True when the drawn cart has a line of the shopper's own for this variant (its price is then known). */
const ownLine = (id) => Boolean((shownCart || drawerCart())?.items.some((l) => l.variant_id === id && !giftOf(l)));

/** The product page's Add, drawn at once: the variant the form sends at the page's own price, and the free
 * items bxgyAdd sends with it (`free`). */
function drawProductAdd(event, free) {
  const line = Array.isArray(event.lines) && event.lines.length === 1 ? event.lines[0] : null; // one item, not a batch
  const id = Number(String(line?.merchandiseId || '').split('/').pop());
  const quantity = Number(line?.quantity) || 1;
  if (!Number.isInteger(id) || id <= 0) return null;
  // A form with its own fields (an engraving, a gift card's recipient) makes a line of its own: not drawn.
  const form = event.target instanceof Element ? event.target.querySelector('form') : null;
  if (form && [...new FormData(form).keys()].some((name) => name.startsWith('properties['))) return null;
  const unit = listedPrice(id);
  if (unit === undefined && !ownLine(id)) return null; // a new line needs its price
  return drawInstant([{ id, quantity, gift: null, unit: unit ?? null }, ...freeItems(free)]);
}

/** A drawer button's Add, drawn at once with the free items sent with it. Its price: the button's own
 * (suggestions), the shop's list less a half-price offer's percent, or the line it adds to. */
function drawDrawerAdd(button, id, free) {
  const half = (data.offers || []).find((o) => o.kind === 'gift' && o.get === id && o.percent < 100);
  const original = Number(button.dataset.bxgyPrice) || listedPrice(id);
  const unit = original && half ? Math.round((original * (100 - half.percent)) / 100) : original;
  const row = button.closest('.bxgy-suggest__item');
  const name = row?.querySelector('.bxgy-suggest__name');
  const fallback = name ? { title: name.textContent.trim(), url: name.getAttribute('href') || '', options: [],
    image: (row.querySelector('img')?.getAttribute('src') || '').replace(/([?&]width=)\d+/, '$1250') } : null;
  if (!unit && !ownLine(id)) return null;
  return drawInstant([{ id, quantity: 1, gift: null, unit: unit || null, original: original || undefined }, ...freeItems(free)], fallback);
}

// The product page's Add from the moment Horizon announces it until bxgyAdd (called right after, in the same
// task) has said which free items go with it: then both are drawn together, before the browser paints.
let pendingAdd = null;

// The drawer's Add buttons: suggestions, "Add 1 more", half price (one listener survives every redraw).
// The item and the free items it earns go in ONE request, so the drawer redraws once, already right.
document.addEventListener('click', async (event) => {
  const button = event.target instanceof Element ? event.target.closest('[data-bxgy-add]') : null;
  if (!button || button.disabled) return;
  event.preventDefault();
  press(button, 'Adding…');
  const suggestion = button.closest('.bxgy-suggest__item');
  suggestion?.classList.add('bxgy-suggest__item--adding'); // pulses while Shopify works
  flyIntoCart(button).catch(() => {}); // runs alongside the request, never delays it
  const id = Number(button.dataset.bxgyAdd);
  const item = { variant_id: id, product_type: button.dataset.bxgyType || '', original_price: Number(button.dataset.bxgyPrice) || 0 };
  const earned = plan(withAdded(known, item), offers, syncer.skipped());
  // Sent together only from a cart that is surely current; a change to a free line waits for the queue's check.
  const together = syncer.quiet() && !Object.keys(earned.update).length ? earned.add : [];
  const drawn = drawDrawerAdd(button, id, together); // in the drawer at once, before Shopify answers
  drawn?.reveal();
  const ticket = syncer.begin(); // a cart change like any other
  let answer = { ok: false };
  try {
    answer = await addWithFree({ id, quantity: 1 }, together);
  } catch (error) {
    console.error('bxgy-cart', error); // offline or a bad answer: let the shopper try again
  } finally {
    syncer.finish();
  }
  suggestion?.classList.remove('bxgy-suggest__item--adding');
  if (!answer.ok) {
    drawn?.undo(); // Shopify refused: the drawer goes back to what it was
    release(button);
    return;
  }
  const cart = cartFrom(answer.json); // the whole cart, from the redrawn drawer
  const lines = cart ? cart.items : merge(known, answer.json.items || []);
  announce(cart ? { ...cart, sections: answer.json.sections } : answer.json, lines);
  if (drawn) drawn.settle(); // the lines were already in view: no second animation
  else showAdded(answer.json.items || []); // the new lines light up where they land
  syncer.schedule(lines, ticket); // one more look; it sends nothing when the cart is right
});

/** The order codes in the cart, as the drawer drew them (data-bxgy-codes): no request needed. */
function codesOnPage(button) {
  const holder = button.closest('[data-bxgy-codes]');
  return (holder?.dataset.bxgyCodes || '').split(',').filter(Boolean);
}

// "Apply BREW10" buttons in the drawer's coupon list. One request to apply; if Shopify refuses the code
// (the cart changed meanwhile), a second one puts the codes back as they were.
document.addEventListener('click', async (event) => {
  const button = event.target instanceof Element ? event.target.closest('[data-bxgy-code]') : null;
  if (!button || button.disabled) return;
  event.preventDefault();
  const code = button.dataset.bxgyCode;
  press(button, 'Applying…');
  syncer.begin(); // a cart change like any other
  let answer = { ok: false };
  let refused = false;
  try {
    const before = codesOnPage(button);
    answer = await post('update', { discount: codesAfter(before, code, data.coupons || []).join(',') });
    refused = answer.ok && refusedCode(answer.json, code);
    if (refused) answer = await post('update', { discount: before.join(',') });
  } catch (error) {
    console.error('bxgy-cart', error); // offline or a bad answer: let the shopper try again
  } finally {
    syncer.finish();
  }
  if (!answer.ok) {
    release(button);
    return;
  }
  announce(answer.json, answer.json.items || known);
  if (refused) {
    const again = document.querySelector(`[data-bxgy-code="${code}"]`); // the redrawn button
    if (again) again.textContent = 'Not for this cart yet';
  }
});

/** One cart change of ours that the theme should redraw: begin, post, finish, announce, then one more look. */
async function change(button, label, name, body, undo) {
  press(button, label);
  const ticket = syncer.begin();
  let answer = { ok: false };
  try {
    answer = await post(name, body);
  } catch (error) {
    console.error('bxgy-cart', error); // offline or a bad answer: let the shopper try again
  } finally {
    syncer.finish();
  }
  if (!answer.ok) {
    undo();
    release(button);
    return;
  }
  const lines = answer.json.items || known;
  announce(answer.json, lines);
  syncer.schedule(lines, ticket);
}

// Remove on a free item: the line goes, and the offer is remembered as declined in the same request, so the
// free item is not added straight back. Every other line keeps Horizon's own remove button.
document.addEventListener('click', (event) => {
  const button = event.target instanceof Element ? event.target.closest('[data-bxgy-decline]') : null;
  if (!button || button.disabled) return;
  event.preventDefault();
  const offer = button.dataset.bxgyDecline;
  declined.add(offer);
  change(button, 'Removing…', 'update',
    { updates: { [button.dataset.bxgyKey]: 0 }, attributes: { _bxgy_declined: declinedValue() } },
    () => declined.delete(offer));
});

// "Add it back" in the drawer: forget the decline; the queue then adds the free item in its next look.
document.addEventListener('click', (event) => {
  const button = event.target instanceof Element ? event.target.closest('[data-bxgy-undecline]') : null;
  if (!button || button.disabled) return;
  event.preventDefault();
  const offer = button.dataset.bxgyUndecline;
  declined.delete(offer);
  change(button, 'Adding…', 'update', { attributes: { _bxgy_declined: declinedValue() } }, () => declined.add(offer));
});

/** True when Chrome fetched this page on hover (layout/theme.liquid): it may be a few seconds old. */
function fetchedOnHover() {
  return globalThis.performance?.getEntriesByType?.('navigation')?.[0]?.deliveryType === 'navigational-prefetch';
}

/** Same lines and quantities, in any order. */
function sameCart(a, b) {
  const sign = (lines) => lines.map((line) => `${line.key}*${line.quantity}`).sort().join(',');
  return sign(a) === sign(b);
}

if (fetchedOnHover()) {
  // The cart may have changed between the hover and the click: read it once; if it did, the drawer and the
  // cart count are redrawn from Shopify (the theme fetches the drawer when an update brings no HTML).
  read()
    .then((lines) => {
      if (!sameCart(lines, known)) announce(null, lines);
      syncer.schedule(lines, syncer.pageTicket());
    })
    .catch((error) => console.error('bxgy-cart', error));
} else if (known.length) {
  // A cart kept from an earlier visit may already qualify: put it right once, without fetching anything.
  syncer.schedule(known, syncer.pageTicket());
}
