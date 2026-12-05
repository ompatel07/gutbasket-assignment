/**
 * Daily Brew: the Buy X Get Y rules and the queue that keeps free items in step with the cart.
 * No browser code here, so Node can test it on its own (shopify/tests/bxgy-core.test.mjs).
 * theme.py puts this file inside bxgy-cart.js when it uploads the theme, so the store loads one script.
 *
 * An offer's "buy" items are either a list of variant ids or every product of one product type, such as
 * all 375 single-origin lots. A type costs the same to check for 4 products or 4,000: no id lists.
 */

/** The offer a cart line was added for, or null for the customer's own lines. */
export function giftOf(line) {
  return (line.properties && line.properties._bxgy_gift) || line.gift || null;
}

/** True if the cart line is one of the items in `group` ({ids: [variant ids]} or {type: 'Product type'}). */
export function matches(line, group) {
  if (group.ids) return group.ids.includes(line.variant_id);
  return line.product_type === group.type;
}

/** A line's unit price before discounts, in cents (0 when the page does not know it). */
export function unitPrice(line) {
  return line.original_price ?? line.price ?? 0;
}

/** The customer's cheapest line among the offer's items: what a "buy N, get M free" offer gives free. */
export function cheapest(lines, group) {
  let best = null;
  for (const line of lines) {
    if (giftOf(line) || !matches(line, group)) continue;
    if (!best || unitPrice(line) < unitPrice(best)) best = line;
  }
  return best;
}

/**
 * "Buy N, get M free" on the same items (kind "same"). Shopify gives M free for every N + M units in the
 * cart, the cheapest ones. So when the customer's own units leave a part set that already holds N
 * bought ones, the cart is short of free units: add exactly enough to finish the set, no more. Then
 * every unit added is free, and the customer never ends up paying for one they did not choose.
 * Example, buy 2 get 1: own 2 -> add 1; own 3 -> add 0 (Shopify already makes one free); own 5 -> add 1.
 */
function wantedSame(lines, offer) {
  let own = 0;
  for (const line of lines) {
    if (!giftOf(line) && matches(line, offer.buy)) own += line.quantity;
  }
  const size = offer.buy_qty + offer.get_qty;
  const sets = Math.floor(own / size);
  const rest = own % size;
  if (rest < offer.buy_qty) return 0;
  if (offer.limit && sets >= offer.limit) return 0;
  return size - rest;
}

/** How many free units the cart should hold for one offer, given the customer's own lines. */
export function wanted(lines, offer) {
  if (offer.kind === 'same') return wantedSame(lines, offer);
  let bought = 0;
  let own = 0;
  for (const line of lines) {
    if (giftOf(line)) continue;
    if (matches(line, offer.buy)) bought += line.quantity;
    if (line.variant_id === offer.get) own += line.quantity;
  }
  let earned = Math.floor(bought / offer.buy_qty) * offer.get_qty;
  if (offer.limit) earned = Math.min(earned, offer.limit * offer.get_qty);
  // Units of the free item the customer added themselves get the discount already: add only the rest.
  return Math.max(0, earned - own);
}

/**
 * What has to change so every FREE item matches the cart: the gifts, and the free units of "buy N, get M
 * free" offers. Half-price items are never added for the customer (they would pay for something they did
 * not choose): the drawer offers them with a button.
 * @returns {{add: Array<{id: number, quantity: number, properties: object}>, update: Record<string, number>}}
 */
export function plan(lines, offers, skip = new Set()) {
  const add = [];
  const update = {};
  for (const offer of offers) {
    if (offer.percent !== 100 || (offer.kind !== 'gift' && offer.kind !== 'same')) continue;
    const want = skip.has(offer.id) ? 0 : wanted(lines, offer);
    let giftLines = lines.filter((line) => giftOf(line) === offer.id);
    let get = offer.get;
    if (offer.kind === 'same') {
      const best = cheapest(lines, offer.buy);
      get = best ? best.variant_id : null;
      // The free unit is a copy of the customer's cheapest item, the unit Shopify makes free. If it no
      // longer is (that item was removed, or a cheaper one added), swap it.
      if (best && want > 0 && giftLines.some((line) => line.variant_id !== best.variant_id)) {
        giftLines.forEach((line) => { update[line.key] = 0; });
        giftLines = [];
        add.push({ id: get, quantity: want, properties: { _bxgy_gift: offer.id } });
        continue;
      }
    }
    const have = giftLines.reduce((sum, line) => sum + line.quantity, 0);
    if (have === want) continue;
    if (!giftLines.length) {
      if (get) add.push({ id: get, quantity: want, properties: { _bxgy_gift: offer.id } });
      continue;
    }
    giftLines.forEach((line, index) => {
      update[line.key] = index === 0 ? want : 0;
    });
  }
  return { add, update };
}

/** The cart with `quantity` more units of `item` ({variant_id, product_type, original_price}): the
 * customer's own line of that item grows, or a new line is added. Used to send an item and the free items
 * it earns in one request. */
export function withAdded(lines, item, quantity = 1) {
  const own = lines.find((line) => !giftOf(line) && line.variant_id === item.variant_id);
  if (own) return lines.map((line) => (line === own ? { ...line, quantity: line.quantity + quantity } : line));
  return [...lines, { key: `new:${item.variant_id}`, quantity, properties: {}, ...item }];
}

// The fields a product form may send. Anything else (a file upload, a field an app added) and the form is
// left to the theme as it is: we only send what we know Shopify reads the same way in JSON.
const FORM_FIELDS = new Set(['form_type', 'utf8', 'id', 'quantity', 'product-id', 'section-id', 'sections', 'selling_plan']);

/** The product form's fields ([name, value] pairs) as one item for /cart/add.js in JSON:
 * {id, quantity, properties, selling_plan}. Null when the form holds anything else. */
export function formItem(entries) {
  const item = { id: 0, quantity: 1 };
  const properties = {};
  for (const [name, value] of entries) {
    if (typeof value !== 'string') return null; // a file
    if (name.startsWith('properties[') && name.endsWith(']')) properties[name.slice('properties['.length, -1)] = value;
    else if (!FORM_FIELDS.has(name)) return null;
    else if (name === 'id') item.id = Number(value);
    else if (name === 'quantity') item.quantity = Number(value);
    else if (name === 'selling_plan' && value) item.selling_plan = Number(value);
  }
  if (!Number.isInteger(item.id) || item.id <= 0 || !Number.isInteger(item.quantity) || item.quantity <= 0) return null;
  if (Object.keys(properties).length) item.properties = properties;
  return item;
}

const CART_START = '<script type="application/json" data-bxgy-cart>';
const CART_END = '</script>';

/** The cart that snippets/bxgy-cart-json.liquid writes into the drawer's HTML, so a request that redraws the
 * drawer also brings the cart back and nothing has to read it again. The fields are the ones /cart.js uses.
 * Null when it is not there or not complete: then the theme reads the cart as before. */
export function cartInHtml(html) {
  if (typeof html !== 'string') return null;
  const start = html.indexOf(CART_START);
  const end = start < 0 ? -1 : html.indexOf(CART_END, start);
  return end < 0 ? null : readCart(html.slice(start + CART_START.length, end));
}

/** The cart from the JSON text of snippets/bxgy-cart-json.liquid, or null when it is not complete. */
export function readCart(text) {
  let cart;
  try {
    cart = JSON.parse(text);
  } catch {
    return null;
  }
  const whole = (n) => Number.isInteger(n) && n >= 0;
  const lineOk = (line) => line && typeof line.key === 'string' && whole(line.variant_id) && whole(line.quantity) && whole(line.final_line_price);
  const ok = cart && typeof cart.currency === 'string' && cart.currency.length === 3 && whole(cart.item_count)
    && whole(cart.total_price) && Array.isArray(cart.items) && cart.items.every(lineOk);
  return ok ? cart : null;
}

/** Money in cents written with the shop's money format, as Shopify's `money` filter writes it: "${{amount}}"
 * gives "$13.99", "${{amount}} USD" gives "$13.99 USD". */
export function formatMoney(cents, format) {
  const amount = (decimals, thousands, point) => {
    const [whole, part] = (Math.abs(cents) / 100).toFixed(decimals).split('.');
    const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, thousands);
    return (cents < 0 ? '-' : '') + (part ? grouped + point + part : grouped);
  };
  const values = {
    amount: () => amount(2, ',', '.'),
    amount_no_decimals: () => amount(0, ',', '.'),
    amount_with_comma_separator: () => amount(2, '.', ','),
    amount_no_decimals_with_comma_separator: () => amount(0, '.', ','),
    amount_with_apostrophe_separator: () => amount(2, "'", '.'),
  };
  return String(format || '{{amount}}').replace(/{{\s*(\w+)\s*}}/g, (all, name) => (values[name] ? values[name]() : all));
}

/** The line key the drawer gives a line it shows before Shopify has made it (n: its number on the page). */
export const instantKey = (id, gift, n = 0) => `instant:${n}:${id}:${gift || ''}`;

/** What a line costs under a "second one at half price" offer (kind "pair"): in every set of buy_qty + get_qty
 * units, get_qty are cheaper by the offer's percent. Null when no such offer covers the line, or its price
 * before discounts is not known: then the line keeps its price per unit. */
export function pairPrice(line, offers) {
  const offer = offers.find((o) => o.kind === 'pair' && !giftOf(line) && matches(line, o.buy));
  if (!offer || !Number.isInteger(line.original_price)) return null;
  const sets = Math.min(Math.floor(line.quantity / (offer.buy_qty + offer.get_qty)), offer.limit ?? Infinity);
  return line.original_price * line.quantity - Math.round((sets * offer.get_qty * line.original_price * offer.percent) / 100);
}

/** A "second one half price" offer's lines once more of its item came in: the cart's price for all of them is
 * pairPrice; the difference goes to an older line that was not in a pair yet (as Shopify moves the discount).
 * Each line in a pair lists the offer's name: Shopify fills the pairs from the oldest line, at the bottom. */
function settlePairs(lines, id, offer, made) {
  const own = lines.filter((l) => l.variant_id === id && !giftOf(l));
  const quantity = own.reduce((sum, l) => sum + l.quantity, 0);
  const original = own.find((l) => Number.isInteger(l.original_price))?.original_price;
  const target = pairPrice({ variant_id: id, product_type: own[0].product_type, quantity, original_price: original }, [offer]);
  if (target === null) return;
  const name = offer.title || offer.id;
  const unpaired = own.find((l) => !made.has(l.key) && !l.discounts.includes(name)) || own[0];
  unpaired.final_line_price += target - own.reduce((sum, l) => sum + l.final_line_price, 0);
  let covered = Math.min(Math.floor(quantity / (offer.buy_qty + offer.get_qty)), offer.limit ?? Infinity) * (offer.buy_qty + offer.get_qty);
  for (const line of [...own].reverse()) {
    const inPair = covered > 0;
    covered -= line.quantity;
    line.discounts = line.discounts.filter((d) => d !== name);
    if (inPair) line.discounts.push(name);
  }
}

/**
 * The cart as it will be once `items` are added, worked out before Shopify answers, so the drawer can show it
 * at once (as gutbasket.com does). Shopify's answer, a second later, is drawn over it. What Shopify does, as
 * seen on the store's own answers:
 *   - A new item is a new line at the top; of several sent together, the last one ends on top.
 *   - More of an item adds to its line, at that line's price per unit, unless the line carries an offer (its
 *     discounts are listed under it) or a "second one half price": Shopify then keeps the new units on a line
 *     of their own, just above it, at the full price, and moves a pair's discount to the line it now pairs.
 *   - A free item lists its offer's name, and so does the line that earns it.
 * @param {{items: Array<object>, item_count: number, total_price: number}} cart - from bxgy-cart-json (each
 *   line with `discounts`: the names Shopify lists under it), or an earlier preview
 * @param {Array<{id: number, quantity: number, gift?: string|null, unit?: number|null, original?: number}>} items -
 *   unit: cents per unit as the shopper will pay (0 for a free item, null when only its line knows);
 *   original: before discounts, when it differs (a half-price item)
 * @param {Array<object>} [offers] - every offer (data.offers): free items' and pairs' names
 * @returns {{cart: object, fresh: Array<object>, grown: Array<object>}} fresh: new lines; grown: lines already
 *   there that change. Both {key, id, quantity, gift, unit, original, line_price, names}; cart.items in order.
 */
export function preview(cart, items, offers = []) {
  const lines = cart.items.map((line) => ({ ...line, discounts: [...(line.discounts || [])] }));
  const made = new Set();
  let serial = lines.filter((l) => String(l.key).startsWith('instant:')).length;
  const nameOf = (id) => offers.filter((o) => o.id === id).map((o) => o.title || o.id);
  for (const item of items) {
    const gift = item.gift || null;
    const at = lines.findIndex((l) => l.variant_id === item.id && giftOf(l) === gift);
    const same = at < 0 ? null : lines[at];
    const probe = same || { variant_id: item.id, product_type: item.type || '' };
    const pair = gift ? null : offers.find((o) => o.kind === 'pair' && matches(probe, o.buy)) || null;
    if (same && (gift || made.has(same.key) || (!same.discounts.length && !pair))) {
      const unit = same.quantity ? same.final_line_price / same.quantity : item.unit ?? 0;
      same.quantity += item.quantity;
      same.final_line_price = Math.round(unit * same.quantity);
    } else {
      const unit = item.unit ?? same?.original_price ?? 0;
      const line = { key: instantKey(item.id, gift, serial++), variant_id: item.id, quantity: item.quantity,
        final_line_price: unit * item.quantity, original_price: item.original ?? same?.original_price ?? unit,
        product_type: probe.product_type, properties: { _bxgy_gift: gift }, discounts: gift ? nameOf(gift) : [] };
      lines.splice(same ? at : 0, 0, line);
      made.add(line.key);
    }
    if (pair) settlePairs(lines, item.id, pair, made);
  }
  for (const line of lines.filter((l) => made.has(l.key) && giftOf(l))) { // the line that earns a free item
    const offer = offers.find((o) => o.id === giftOf(line) && o.kind === 'gift');
    const buyer = offer && lines.find((l) => made.has(l.key) && !giftOf(l) && matches(l, offer.buy));
    if (buyer && !buyer.discounts.includes(offer.title || offer.id)) buyer.discounts.push(offer.title || offer.id);
  }
  const before = new Map(cart.items.map((l) => [l.key, l]));
  const sum = (list) => list.reduce((total, l) => total + l.final_line_price, 0);
  const saved = (list) => list.reduce((total, l) => total + (Number.isInteger(l.original_price) ? l.original_price * l.quantity - l.final_line_price : 0), 0);
  const view = (l) => ({ key: l.key, id: l.variant_id, quantity: l.quantity, gift: giftOf(l), line_price: l.final_line_price,
    unit: l.quantity ? Math.round(l.final_line_price / l.quantity) : 0, original: l.original_price, names: l.discounts });
  const changed = (l) => {
    const was = before.get(l.key);
    return was.quantity !== l.quantity || was.final_line_price !== l.final_line_price
      || (was.discounts || []).join('\n') !== l.discounts.join('\n');
  };
  return {
    cart: { ...cart, items: lines, item_count: cart.item_count + items.reduce((n, item) => n + item.quantity, 0),
      total_price: cart.total_price + sum(lines) - sum(cart.items),
      total_discount: (cart.total_discount || 0) + saved(lines) - saved(cart.items) }, // "you save", in the strip
    fresh: lines.filter((l) => made.has(l.key)).map(view),
    grown: lines.filter((l) => !made.has(l.key) && changed(l)).map(view),
  };
}

/** The discount codes to send when the shopper applies `code`. Order coupons (catalog.COUPONS) do not combine
 * with each other, so the new one replaces any other; every other code (free shipping, one the shopper typed)
 * stays. Shopify compares codes without case. */
export function codesAfter(current, code, orderCoupons) {
  const order = new Set(orderCoupons.map((c) => c.toUpperCase()));
  const keep = current.filter((c) => !order.has(c.toUpperCase()) && c.toUpperCase() !== code.toUpperCase());
  return [...keep, code];
}

/** True when Shopify's answer lists `code` as not applicable to this cart. */
export function refusedCode(cart, code) {
  return (cart.discount_codes || []).some((d) => d.code.toUpperCase() === code.toUpperCase() && d.applicable === false);
}

/** The cart after /cart/add.js: the lines it returns replace lines with the same key, the rest are new. */
export function merge(lines, added) {
  const byKey = new Map(added.map((line) => [line.key, line]));
  const known = new Set(lines.map((line) => line.key));
  return lines.map((line) => byKey.get(line.key) || line).concat(added.filter((line) => !known.has(line.key)));
}

/**
 * Keeps free items in step with the cart: one sync at a time, always from the newest cart.
 *
 * When cart changes overlap (two of the shopper's, or one of theirs and one of ours), Shopify may apply
 * them in either order, so the cart that came back with one of them can be out of date. The theme
 * announces a change when its request STARTS: call begin() then, and finish() when it is answered.
 * A cart is used as it is only if its change was the only one on its way from start to answer, and
 * none has started since: then it is certainly the cart Shopify holds. Otherwise it is read again
 * before anything is decided. Usually changes do not overlap, so this costs no extra request.
 *
 * @param {object} io
 * @param {Array<object>} io.offers - the gift offers
 * @param {(name: 'add' | 'update', body: object) => Promise<{ok: boolean, json: object}>} io.post
 * @param {() => Promise<Array<object>>} io.read - the cart lines, fresh from Shopify
 * @param {(json: object | null, lines: Array<object>) => void} io.announce - tells the page what changed
 * @param {(error: unknown) => void} [io.onError]
 * @param {Set<string>} [io.declined] - offers whose free item the shopper removed: never added back by itself
 */
export function createSyncer({ offers, post, read, announce, onError = () => {}, declined = new Set() }) {
  const unavailable = new Set(); // offers whose free item could not be added (sold out): not retried this visit
  /** The offers to leave alone: sold out this visit, or removed by the shopper. */
  const skipped = () => new Set([...unavailable, ...declined]);
  let queue = Promise.resolve();
  let newest = null;
  let changes = 0; // cart changes started on this page: the theme's and ours
  let inFlight = 0; // cart changes on their way now
  let waiting = 0; // syncs queued or running

  /** A cart change starts. The ticket records whether it was alone and where it came in the order. */
  function begin() {
    const ticket = { alone: inFlight === 0, number: changes };
    changes += 1;
    inFlight += 1;
    return ticket;
  }

  function finish() {
    inFlight -= 1;
  }

  /** True if the cart that came back with this change is still the cart Shopify holds. */
  function upToDate(ticket) {
    return Boolean(ticket) && ticket.alone && changes === ticket.number + 1;
  }

  async function write(name, body) {
    begin();
    try {
      return await post(name, body);
    } finally {
      finish();
    }
  }

  /** One pass: the updates, then the adds. `again` allows one more pass from the cart Shopify sent back. */
  async function sync(lines, again = true) {
    let current = lines;
    const { add, update } = plan(current, offers, skipped());
    if (Object.keys(update).length) {
      const { ok, json } = await write('update', { updates: update });
      if (!ok) return again ? sync(await read(), false) : undefined; // a line changed under us: start from the real cart
      current = json.items;
      announce(json, current);
    }
    if (add.length) {
      const { ok, json } = await write('add', { items: add });
      if (ok) {
        current = merge(current, json.items || []);
        announce(json, current);
      } else {
        // Sold out (or the add failed part way): see what Shopify kept, and stop asking for what it refused.
        current = await read();
        for (const item of add) {
          const offer = item.properties._bxgy_gift;
          if (!current.some((line) => giftOf(line) === offer)) unavailable.add(offer);
        }
        announce(null, current);
      }
    }
    // Shopify adds to a line that already exists, and the shopper may have acted meanwhile: check the cart
    // we got back once more, so a count that came out wrong is fixed now and not at the next tap.
    const wrote = add.length || Object.keys(update).length;
    if (wrote && again) {
      const check = plan(current, offers, skipped());
      if (check.add.length || Object.keys(check.update).length) await sync(current, false);
    }
  }

  async function next() {
    if (!newest) return;
    const { lines, ticket } = newest;
    newest = null;
    await sync(lines && upToDate(ticket) ? lines : await read());
  }

  return {
    begin,
    finish,
    /**
     * Queues a sync with the cart that came back with a change (its ticket from begin()). Lines null, or
     * no ticket, means "read the cart first". A burst of calls leads to one sync, from the newest cart.
     */
    schedule(lines, ticket = null) {
      newest = { lines, ticket };
      waiting += 1;
      queue = queue.then(next).catch(onError).finally(() => {
        waiting -= 1;
      });
      return queue;
    },
    /**
     * True when nothing else is changing the cart: at most `own` changes on their way (the caller's own,
     * already begun) and no sync queued or running. Only then is the cart on the page the cart Shopify
     * holds, so free items can be worked out from it and sent with the shopper's item.
     */
    quiet: (own = 0) => inFlight <= own && waiting === 0,
    /** A ticket for the cart drawn into the page: current while nothing has changed since. */
    pageTicket: () => ({ alone: true, number: -1 }),
    /** Resolves when every queued sync has finished (for tests). */
    idle: () => queue,
    unavailable,
    skipped,
  };
}
