/**
 * Daily Brew: the Buy X Get Y rules and the queue that keeps free items in step with the cart.
 * No browser code here, so Node can test it on its own (shopify/tests/bxgy-core.test.mjs).
 * theme.py puts this file inside bxgy-cart.js when it uploads the theme, so the store loads one script.
 *
 * An offer's "buy" items are either a list of variant ids or every product of one product type, such as
 * all 3,736 single-origin lots. A type costs the same to check for 4 products or 4,000: no id lists.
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

/** How many free units the cart should hold for one offer, given the customer's own lines. */
export function wanted(lines, offer) {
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
 * What has to change so every FREE item matches the cart. Half-price items are never added for the
 * customer (they would pay for something they did not choose): the drawer offers them with a button.
 * @returns {{add: Array<{id: number, quantity: number, properties: object}>, update: Record<string, number>}}
 */
export function plan(lines, offers, skip = new Set()) {
  const add = [];
  const update = {};
  for (const offer of offers) {
    if (offer.kind !== 'gift' || offer.percent !== 100) continue;
    const want = skip.has(offer.id) ? 0 : wanted(lines, offer);
    const giftLines = lines.filter((line) => giftOf(line) === offer.id);
    const have = giftLines.reduce((sum, line) => sum + line.quantity, 0);
    if (have === want) continue;
    if (!giftLines.length) {
      add.push({ id: offer.get, quantity: want, properties: { _bxgy_gift: offer.id } });
      continue;
    }
    giftLines.forEach((line, index) => {
      update[line.key] = index === 0 ? want : 0;
    });
  }
  return { add, update };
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
 */
export function createSyncer({ offers, post, read, announce, onError = () => {} }) {
  const unavailable = new Set(); // offers whose free item could not be added (sold out): not retried this visit
  let queue = Promise.resolve();
  let newest = null;
  let changes = 0; // cart changes started on this page: the theme's and ours
  let inFlight = 0; // cart changes on their way now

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
    const { add, update } = plan(current, offers, unavailable);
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
      const check = plan(current, offers, unavailable);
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
      queue = queue.then(next).catch(onError);
      return queue;
    },
    /** A ticket for the cart drawn into the page: current while nothing has changed since. */
    pageTicket: () => ({ alone: true, number: -1 }),
    /** Resolves when every queued sync has finished (for tests). */
    idle: () => queue,
    unavailable,
  };
}
