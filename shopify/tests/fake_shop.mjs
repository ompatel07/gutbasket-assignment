/**
 * A small stand-in for Shopify's cart, for testing the free-item queue without the network.
 * It behaves like the real cart where it matters here:
 *   - every request waits a random time on the way in and on the way back, so requests cross;
 *   - the cart applies requests one at a time, in the order they arrive;
 *   - /cart/add.js adds to a line with the same item and properties instead of making a new one,
 *     and answers with only the lines it touched; /cart/update.js answers with the whole cart;
 *   - adding more than the stock fails with 422 and adds nothing.
 */
export function randomFrom(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export class FakeShop {
  constructor({ types = {}, stock = {}, prices = {}, latency = 20, random = Math.random } = {}) {
    this.types = types; // variant id -> product type
    this.stock = stock; // variant id -> units in stock (missing = plenty)
    this.prices = prices; // variant id -> unit price in cents (missing = 0)
    this.latency = latency; // most milliseconds one way
    this.random = random;
    this.lines = [];
    this.keys = 0;
    this.calls = { add: 0, update: 0, read: 0, customer: 0 };
  }

  copy() {
    return this.lines.map((line) => ({ ...line, properties: { ...line.properties } }));
  }

  async request(apply) {
    await sleep(this.random() * this.latency);
    const answer = apply();
    await sleep(this.random() * this.latency);
    return answer;
  }

  units(id) {
    return this.lines.filter((line) => line.variant_id === id).reduce((sum, line) => sum + line.quantity, 0);
  }

  addNow(items) {
    const asked = {};
    for (const item of items) {
      asked[item.id] = (asked[item.id] || 0) + item.quantity;
      if (this.units(item.id) + asked[item.id] > (this.stock[item.id] ?? Infinity)) {
        return { ok: false, json: { status: 422, description: 'Sold out' } };
      }
    }
    const touched = [];
    for (const item of items) {
      const properties = item.properties || {};
      let line = this.lines.find(
        (l) => l.variant_id === item.id && JSON.stringify(l.properties) === JSON.stringify(properties)
      );
      if (line) line.quantity += item.quantity;
      else {
        this.keys += 1;
        line = { key: `${item.id}:${this.keys}`, variant_id: item.id, product_type: this.types[item.id] || '',
          original_price: this.prices[item.id] || 0, quantity: item.quantity, properties };
        this.lines.push(line);
      }
      touched.push({ ...line, properties: { ...line.properties } });
    }
    return { ok: true, json: { items: touched } };
  }

  cart() {
    const items = this.copy();
    return { items, item_count: items.reduce((sum, line) => sum + line.quantity, 0), sections: { 'cart-drawer-section': '<div></div>' } };
  }

  updateNow(updates) {
    for (const [key, quantity] of Object.entries(updates)) {
      const line = this.lines.find((l) => l.key === key);
      if (!line) return { ok: false, json: { status: 422, description: 'Line not found' } };
      line.quantity = quantity;
    }
    this.lines = this.lines.filter((line) => line.quantity > 0);
    return { ok: true, json: this.cart() };
  }

  // What bxgy-cart.js uses.
  post = (name, body) => {
    this.calls[name] += 1;
    return this.request(() => (name === 'add' ? this.addNow(body.items) : this.updateNow(body.updates)));
  };

  read = () => {
    this.calls.read += 1;
    return this.request(() => this.copy());
  };

  // What the shopper does through the theme. Each returns the cart the theme would announce.
  async customerAdd(id, quantity = 1) {
    this.calls.customer += 1;
    const added = await this.request(() => this.addNow([{ id, quantity }]));
    if (!added.ok) return null;
    return this.request(() => this.copy()); // Horizon reads /cart.json after adding
  }

  async customerSet(key, quantity) {
    this.calls.customer += 1;
    return this.request(() => {
      const line = this.lines.find((l) => l.key === key);
      if (line) line.quantity = quantity;
      this.lines = this.lines.filter((l) => l.quantity > 0);
      return this.copy();
    });
  }
}
