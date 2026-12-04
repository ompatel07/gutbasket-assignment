// The carts the drawer ends up with, for check_offers.py to price in Shopify's own discount engine.
// Reads the shopper's own lines (JSON: [[{variant_id, product_type, original_price, quantity}], ...]),
// applies the store's real rules (bxgy-core.js with the offers theme.py generated) until nothing changes,
// and prints the final carts, free lines tagged. No network.
//   node shopify/tests/drawer_carts.mjs carts.json
import { readFileSync } from 'node:fs';
import { giftOf, plan } from '../theme/assets/bxgy-core.js';
import { storeOffers } from './shoppers.mjs';

const offers = storeOffers();
const carts = JSON.parse(readFileSync(process.argv[2], 'utf8'));
const prices = {};
const types = {};
for (const cart of carts) {
  for (const line of cart) {
    prices[line.variant_id] = line.original_price;
    types[line.variant_id] = line.product_type;
  }
}

/** What Shopify's cart does with the drawer's requests: adds merge into a line with the same item and tag. */
function settle(own) {
  let lines = own.map((line, i) => ({ ...line, key: `own:${i}`, properties: {} }));
  for (let pass = 0; pass < 5; pass += 1) {
    const { add, update } = plan(lines, offers);
    if (!add.length && !Object.keys(update).length) return lines;
    lines = lines.map((line) => (line.key in update ? { ...line, quantity: update[line.key] } : line)).filter((l) => l.quantity > 0);
    for (const item of add) {
      const same = lines.find((l) => l.variant_id === item.id && giftOf(l) === item.properties._bxgy_gift);
      if (same) same.quantity += item.quantity;
      else lines.push({ key: `free:${item.properties._bxgy_gift}:${item.id}`, variant_id: item.id, quantity: item.quantity,
        properties: item.properties, product_type: types[item.id] || '', original_price: prices[item.id] || 0 });
    }
  }
  throw new Error('the rules did not settle in 5 passes');
}

process.stdout.write(JSON.stringify(carts.map((cart) => settle(cart).map((l) => ({
  variant_id: l.variant_id, quantity: l.quantity, gift: giftOf(l) })))));
