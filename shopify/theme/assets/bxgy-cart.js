/**
 * Daily Brew: free items for Buy X Get Y offers in Horizon's cart drawer.
 *
 * Shopify applies a Buy X Get Y discount only when the "get" item is already in the cart, so a customer
 * who buys a French Press but never adds the mug never gets the free mug. This adds a FREE item by itself
 * when the cart qualifies, and takes it out again when the cart no longer does: gifts, and the free unit of
 * "buy N, get M free" offers. A half-price item is never added for the customer: the drawer shows a
 * one-click button for it (snippets/bxgy-progress.liquid).
 *
 * Speed rules:
 *   - It decides from the cart the theme already received with its own update: no extra fetch.
 *   - It sends a request only when a free item has to change, and that request asks Shopify for the
 *     redrawn cart at the same time (Section Rendering API), so there is no second round trip.
 *   - One sync at a time, always from the newest cart: rapid taps cannot add a gift twice.
 *   - It never blocks the drawer: it runs after the theme's own update has finished.
 *
 * The rules and the queue are in bxgy-core.js (tested in Node); this file connects them to the page.
 * The offers come from snippets/bxgy-data.liquid, generated from shopify/catalog.py.
 */
import { CartLinesUpdateEvent, StandardEvents } from '@shopify/events';
import { codesAfter, createSyncer, merge, plan, refusedCode, withOneMore } from './bxgy-core.js'; // theme.py puts bxgy-core.js here on upload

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

/** What is being added, for the drawer to show at once: from the product page's own data (name, size, price,
 * picture), or the picture of the product card it was added from. Null when neither is there. */
function adding(event) {
  const line = Array.isArray(event.lines) ? event.lines[0] : null;
  const id = line ? String(line.merchandiseId || '').split('/').pop() : '';
  const quantity = (line && Number(line.quantity)) || 1;
  const variant = data.product?.variants?.[id];
  if (variant) {
    const size = variant.title === 'Default Title' ? '' : variant.title;
    return { title: data.product.title, detail: [size, variant.price].filter(Boolean).join(' · '), image: data.product.image, quantity };
  }
  const card = event.target instanceof Element ? event.target.closest('product-card') : null;
  const picture = card ? card.querySelector('img') : null;
  return picture && picture.alt ? { title: picture.alt, detail: '', image: picture.currentSrc || picture.src, quantity } : null;
}

/** "Adding French Press · 100 g · $2.00", with its picture: shown at the top of the drawer until Shopify's
 * answer is drawn. Built with textContent, never HTML. */
function pendingRow(item) {
  const row = document.createElement('div');
  row.className = 'bxgy-pending';
  row.setAttribute('role', 'status');
  if (item.image) {
    const picture = document.createElement('img');
    picture.src = item.image;
    picture.alt = '';
    picture.width = 56;
    picture.height = 56;
    row.append(picture);
  }
  const text = document.createElement('span');
  text.className = 'bxgy-pending__text';
  const title = document.createElement('strong');
  title.textContent = `Adding ${item.quantity > 1 ? `${item.quantity} x ` : ''}${item.title}`;
  text.append(title);
  if (item.detail) {
    const detail = document.createElement('span');
    detail.textContent = item.detail;
    text.append(detail);
  }
  const spinner = document.createElement('span');
  spinner.className = 'bxgy-pending__spinner';
  spinner.setAttribute('aria-hidden', 'true');
  row.append(text, spinner);
  return row;
}

// A product added anywhere on the page: the drawer slides in at once, before Shopify answers, not after the
// round trip. Horizon opens it at once only when the cart already has items; an empty cart waits for the
// answer, so here it opens too. Horizon draws the new cart only after two requests (the add, then the cart
// again), so until then the drawer shows what is being added, with its picture, name, size and price.
document.addEventListener(StandardEvents.cartLinesUpdate, (event) => {
  if (announcing || event.action !== 'add') return;
  const drawer = document.querySelector('cart-drawer-component[auto-open]'); // the theme setting is on
  const shell = drawer ? drawer.closest('theme-drawer') : null;
  if (!shell) return;
  if (event.target instanceof Element && event.target.closest('dialog:modal')) return; // quick add: Horizon opens it after that window closes
  const item = adding(event);
  const row = item ? pendingRow(item) : null;
  if (row) {
    drawer.querySelector('.bxgy-pending')?.remove(); // a quicker second tap replaces the first
    const anchor = drawer.querySelector('.cart-drawer--empty .theme-drawer__title') || drawer.querySelector('.theme-drawer__header');
    if (anchor) anchor.after(row);
    else drawer.prepend(row);
  }
  if (shell.isOpen && !row) return;
  const wasEmpty = known.length === 0;
  drawer.classList.add('bxgy-adding');
  if (!shell.isOpen) shell.open();
  const done = (result) => {
    if (result?.detail?.didError && wasEmpty) shell.close(); // nothing was added: back to the product and its message
    requestAnimationFrame(() => requestAnimationFrame(() => { // after the redraw
      drawer.classList.remove('bxgy-adding');
      row?.remove();
    }));
  };
  if (event.promise) event.promise.then(done, () => done({ detail: { didError: true } }));
  else done();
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

// The drawer's Add buttons: suggestions, "Add 1 more", half price (one listener survives every redraw).
// The item and the free items it earns go in ONE request, so the drawer redraws once, already right.
document.addEventListener('click', async (event) => {
  const button = event.target instanceof Element ? event.target.closest('[data-bxgy-add]') : null;
  if (!button || button.disabled) return;
  event.preventDefault();
  press(button, 'Adding…');
  flyIntoCart(button).catch(() => {}); // runs alongside the request, never delays it
  const id = Number(button.dataset.bxgyAdd);
  const item = { variant_id: id, product_type: button.dataset.bxgyType || '', original_price: Number(button.dataset.bxgyPrice) || 0 };
  const earned = plan(withOneMore(known, item), offers, syncer.skipped());
  const together = Object.keys(earned.update).length ? [] : earned.add; // a change to a free line waits for the check
  const ticket = syncer.begin(); // a cart change like any other
  let answer = { ok: false };
  try {
    answer = await post('add', { items: [{ id, quantity: 1 }, ...together] });
    if (!answer.ok && together.length) answer = await post('add', { items: [{ id, quantity: 1 }] }); // a free item sold out
  } catch (error) {
    console.error('bxgy-cart', error); // offline or a bad answer: let the shopper try again
  } finally {
    syncer.finish();
  }
  if (!answer.ok) {
    release(button);
    return;
  }
  const lines = merge(known, answer.json.items || []);
  announce(answer.json, lines);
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

// A cart kept from an earlier visit may already qualify: put it right once, without fetching anything.
if (known.length) syncer.schedule(known, syncer.pageTicket());
