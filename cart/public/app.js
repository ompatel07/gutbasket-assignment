// Daily Brew demo shop. Plain JS, no libraries. Text goes in through textContent, never as HTML.
// No-lag rules: the cart updates on screen at once and the server's price follows; searches and price
// checks wait for a pause and cancel the older request, so a slow answer never overwrites a newer one.
// Every price shown comes from the server (POST /api/price); the page never does the money sums.
"use strict";
const $ = id => document.getElementById(id);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
const link = (href, text, cls) => { const a = el("a", cls, text); a.href = href; return a; };
const rupees = p => (p < 0 ? "−" : "") + "₹" + Math.floor(Math.abs(p) / 100).toLocaleString("en-IN") + (Math.abs(p) % 100 ? "." + String(Math.abs(p) % 100).padStart(2, "0") : "");
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const STORE = "daily-brew-shop-v2";
const PICTURES = { "cold-brew": "cold-brew", beans: "beans", instant: "instant", brewers: "brewers", accessories: "accessories", bundle: "bundle" };
const DEMO_CODES = ["BREW15", "FLAT100", "BUNDLE10", "BEANS20", "LAUNCH50", "DIWALI10", "SOON25", "FIRST10"];
const FREE_SHIPPING_ABOVE = 49_900;

const saved = loadSaved();

function loadSaved() {
  // A damaged or hand-edited saved cart must not stop the shop from opening: keep only valid lines.
  // Prices saved here are only shown until the server's price arrives; the server never trusts them.
  try {
    const data = JSON.parse(localStorage.getItem(STORE) || "{}");
    const cart = {};
    for (const [sku, l] of Object.entries(data.cart || {})) {
      if (/^[A-Z0-9-]{1,40}$/.test(sku) && Number.isInteger(l?.qty) && l.qty >= 1 && l.qty <= 99)
        cart[sku] = { qty: l.qty, name: String(l.name || sku), price: Number.isInteger(l.price) ? l.price : 0,
                      kind: l.kind === "bundle" ? "bundle" : "product", category: String(l.category || "") };
    }
    return { cart, coupon: typeof data.coupon === "string" ? data.coupon.slice(0, 30) : "",
             payment: data.payment === "cod" ? "cod" : "prepaid", customer: typeof data.customer === "string" ? data.customer.slice(0, 64) : "" };
  } catch (e) { return {}; }
}
const decode = text => { try { return decodeURIComponent(text); } catch (e) { return text; } };
const state = {
  cart: saved.cart || {},              // sku -> {qty, name, price, kind, category}
  coupon: saved.coupon || "",
  payment: saved.payment || "prepaid",
  customer: saved.customer || "",
  quote: null, suggestions: [], pricing: false,
  offers: { live: [], upcoming: [] }, categories: [], checkoutKey: null,
};
let nav = 0;                           // bumps on every page change, so a late answer for an old page is ignored

function save() {
  localStorage.setItem(STORE, JSON.stringify({ cart: state.cart, coupon: state.coupon, payment: state.payment, customer: state.customer }));
}

// --- requests that cancel their own older copies ---------------------------------------------------
const inflight = {};
async function api(name, path, body) {
  inflight[name]?.abort();
  const control = new AbortController();
  inflight[name] = control;
  const res = await fetch(path, body === undefined ? { signal: control.signal }
    : { method: "POST", signal: control.signal, headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
  const timing = res.headers.get("server-timing");
  if (timing) $("timing").textContent = `Last request (${name.split(":")[0]}): ${timing.split("dur=")[1]} ms of work on the server.`;
  let data;
  try { data = await res.json(); }
  catch (e) { if (e.name === "AbortError") throw e; throw new ServerDown(res.status); }   // an error page, not the API
  return { status: res.status, data, ms: timing ? parseFloat(timing.split("dur=")[1]) : null, copy: res.headers.get("x-shop-copy") };
}

class ServerDown extends Error {
  constructor(status) { super(`The shop's server did not answer properly (HTTP ${status}).`); this.name = "ServerDown"; }
}

function serverDown(e) {
  const v = page("The shop is not answering", e.message + " Please try again in a moment.");
  const retry = el("button", "buy", "Try again"); retry.type = "button";
  retry.onclick = () => location.reload();
  v.append(retry);
}
const quiet = e => { if (e.name !== "AbortError") throw e; };
function debounce(fn, ms) { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; }

// --- small building blocks ------------------------------------------------------------------------------
function picture(item, cls) {
  const box = el("span", `pic ${cls || ""} tone-${[...item.sku].reduce((n, c) => n + c.charCodeAt(0), 0) % 6}`);
  const img = el("img");
  img.src = `img/${PICTURES[item.category] || "bundle"}.svg`; img.alt = ""; img.loading = "lazy"; img.width = 96; img.height = 96;
  box.append(img);
  return box;
}

function offersFor(item) {
  if (item.kind === "bundle") return [];
  return state.offers.live.filter(o => o.skus.includes(item.sku) || (o.kind === "percent" && o.category === item.category));
}

function priceTag(item) {
  const tag = el("div", "price", rupees(item.price));
  if (item.mrp > item.price) {
    tag.append(el("s", "mrp", rupees(item.mrp)));
    tag.append(el("span", "save", `Save ${rupees(item.mrp - item.price)}` + (item.kind === "bundle" ? " vs separately" : "")));
  }
  return tag;
}

function addButton(item, qty = () => 1) {
  const b = el("button", "add", item.in_stock ? "Add to cart" : "Out of stock");
  b.type = "button"; b.disabled = !item.in_stock;
  b.onclick = () => add(item, qty());
  return b;
}

function card(item) {
  const li = el("li", "card");
  const a = link("#/p/" + encodeURIComponent(item.sku), "", "card-link");
  a.append(picture(item), el("span", "name", item.name));
  const badges = el("div", "badges");
  if (item.kind === "bundle") badges.append(el("span", "badge pack", item.rule && item.rule !== "VALUE" ? "package · made by rule" : "package"));
  offersFor(item).forEach(o => badges.append(el("span", "badge offer", o.badge)));
  if (!item.in_stock) badges.append(el("span", "badge out", "out of stock"));
  else if (item.low_stock) badges.append(el("span", "badge low", "only a few left"));
  li.append(a, badges, el("span", "sku", item.sku), priceTag(item), addButton(item));
  return li;
}

function grid(items) { const ul = el("ul", "grid"); items.forEach(i => ul.append(card(i))); return ul; }

function section(title, ...children) { const s = el("section", "block"); s.append(el("h2", "", title), ...children); return s; }

function page(title, lead) {
  const v = $("view"); v.textContent = "";
  const h = el("h1", "", title); v.append(h);
  if (lead) v.append(el("p", "lead", lead));
  document.title = `${title} · Daily Brew`;
  return v;
}

function toast(text, href, linkText) {
  const t = $("toast"); t.textContent = text;
  if (href) { t.append(" "); t.append(link(href, linkText)); }
  t.hidden = false; clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { t.hidden = true; }, 2800);
}

function days(iso) { return Math.ceil((Date.parse(iso) - Date.now()) / 86_400_000); }

function stepper(value, onChange, label) {
  const box = el("span", "qty");
  const minus = el("button", "", "−"), plus = el("button", "", "+"), n = el("span", "n", String(value));
  minus.type = plus.type = "button";
  minus.setAttribute("aria-label", `One less ${label}`); plus.setAttribute("aria-label", `One more ${label}`);
  minus.dataset.focus = `minus-${label}`; plus.dataset.focus = `plus-${label}`;
  minus.onclick = () => onChange(-1); plus.onclick = () => onChange(+1);
  box.append(minus, n, plus);
  return box;
}

// --- the cart ------------------------------------------------------------------------------------------
function units() { return Object.values(state.cart).reduce((n, l) => n + l.qty, 0); }
function lines() { return Object.entries(state.cart).map(([sku, l]) => ({ sku, qty: l.qty })); }

function add(item, qty = 1) {
  const line = state.cart[item.sku] || { qty: 0, name: item.name, price: item.price, kind: item.kind, category: item.category };
  line.qty = Math.min(99, line.qty + qty);
  state.cart[item.sku] = line;
  changed();
  toast(`Added ${qty} × ${item.name}.`, "#/cart", "View cart");
}

function setQty(sku, qty) {
  if (qty <= 0) delete state.cart[sku];
  else state.cart[sku].qty = Math.min(99, qty);
  changed();
}

function changed() {
  state.checkoutKey = null;           // a different cart is a different checkout
  state.pricing = true;
  state.version = (state.version || 0) + 1;   // answers for an older cart are ignored
  save(); drawCount(); redraw(); reprice();
}

function drawCount() {
  const n = units();
  $("cart-count").textContent = String(n);
  $("cart-link").setAttribute("aria-label", `Cart, ${plural(n, "item")}`);
}

const reprice = debounce(async () => {
  if (!lines().length) { state.quote = null; state.suggestions = []; state.pricing = false; redraw(); return; }
  const version = state.version;
  try {
    const { status, data } = await api("price", "/api/price", { lines: lines(), coupon: state.coupon, payment: state.payment,
      customer_id: state.customer || undefined });
    if (version !== state.version) return;   // the cart changed while this was on its way: a newer price is coming
    if (status === 200) { state.quote = data; state.suggestions = data.suggestions || []; state.error = null; }
    else if (data.error?.code === "unknown_sku") { (data.error.skus || []).forEach(s => delete state.cart[s]); save(); drawCount(); return reprice(); }
    else { state.quote = null; state.error = data.error?.message || "Could not price the cart."; }
    state.pricing = false; redraw();
  } catch (e) {
    if (e.name === "AbortError" || version !== state.version) return;   // replaced by a newer request
    state.pricing = false; state.error = "Could not reach the shop. Please try again."; redraw();
  }
}, 120);

function redraw() { if (redraw.page) redraw.page(); }   // the cart and checkout pages redraw their live parts

// --- pages ----------------------------------------------------------------------------------------------
async function home(token) {
  const v = page("Coffee, fairly priced", "Offers and package prices apply by themselves in the cart, and the cart always picks the best mix for you. Coupon codes go on top when they help.");
  const offers = el("div", "offers");
  v.append(section("Offers running now", offers));
  state.offers.live.forEach(o => offers.append(offerCard(o, false)));
  state.offers.upcoming.forEach(o => offers.append(offerCard(o, true)));
  const guide = el("p", "callout");
  guide.append("New here? ", link("#/guide", "How to test this shop"), ": test carts with the answers worked out, coupon codes to try, and a button that checks every price against the live server.");
  v.append(guide);
  const packs = el("div"), range = el("div");
  v.append(section("Packages", packs), section("Our range", range));
  try {
    const [b, p] = await Promise.all([api("bundles", "/api/bundles?limit=8"), api("range", "/api/products?limit=1")]);
    if (token !== nav) return;
    packs.append(grid(b.data.items), link("#/packages", "All packages →", "more-link"));
    for (const c of state.categories) {
      const items = p.data.featured.filter(i => i.category === c.id);
      if (items.length) { range.append(el("h3", "", c.name)); range.append(grid(items)); }
    }
  } catch (e) { quiet(e); }
}

function offerCard(o, upcoming) {
  const box = el("article", "offer-card" + (upcoming ? " soon" : ""));
  box.append(el("strong", "", o.label));
  const when = upcoming ? `Starts in ${plural(days(o.starts_at), "day")}` : o.ends_at ? `Ends in ${plural(days(o.ends_at), "day")}` : "Running, no end date";
  box.append(el("span", "when", when));
  if (o.category) box.append(link(`#/c/${o.category}`, upcoming ? "See the items" : "Shop the offer"));
  return box;
}

async function category(token, id) {
  const name = state.categories.find(c => c.id === id)?.name || id;
  const v = page(name);
  const own = el("div"), more = el("div");
  v.append(own, more);
  try {
    const { data } = await api("browse", `/api/products?category=${encodeURIComponent(id)}&limit=24`);
    if (token !== nav) return;
    own.append(section("Our range", grid(data.featured)));
    const count = state.categories.find(c => c.id === id)?.count || 0;
    more.append(section(`More from the wider catalog (${(count - data.featured.length).toLocaleString("en-IN")} items)`,
      el("p", "muted small", "Generated items that make the catalog big enough to prove speed. Listed in SKU order, 24 at a time."),
      pager(`/api/products?category=${encodeURIComponent(id)}&limit=24`, data, token)));
  } catch (e) { quiet(e); }
}

function pager(path, first, token) {
  const box = el("div"), list = grid(first.items), more = el("button", "ghost", "Load more");
  let next = first.next;
  more.type = "button"; more.hidden = first.items.length < 24;
  more.onclick = async () => {
    more.disabled = true;
    const { data } = await api("more", `${path}&after=${encodeURIComponent(next)}`);
    if (token !== nav) return;
    data.items.forEach(i => list.append(card(i)));
    next = data.next; more.hidden = data.items.length < 24; more.disabled = false;
  };
  if (!first.items.length) box.append(el("p", "muted", "Nothing more."));
  box.append(list, more);
  return box;
}

async function search(token, text) {
  $("q").value = text;
  const v = page(`Search: ${text}`);
  const status = el("p", "muted small", "Searching…");
  v.append(status);
  try {
    const started = performance.now();
    const path = `/api/products?q=${encodeURIComponent(text)}&limit=24`;
    const { data } = await api("search", path);
    if (token !== nav) return;
    const found = data.featured.length + (data.packages || []).length + data.items.length;
    status.textContent = found ? `Found in ${Math.round(performance.now() - started)} ms.` : "";
    if (!found) {
      const tip = el("p", "callout", "Nothing found. Try ");
      ["hazelnut", "decaf", "kit", "party", "CB-", "IN-00"].forEach((w, i) => { if (i) tip.append(", "); tip.append(link(`#/search?q=${encodeURIComponent(w)}`, w)); });
      v.append(tip);
      return;
    }
    if (data.featured.length) v.append(section("Our range", grid(data.featured)));
    if ((data.packages || []).length) v.append(section("Packages", grid(data.packages)));
    if (data.items.length) v.append(section("Wider catalog", pager(path, data, token)));
  } catch (e) { quiet(e); }
}

async function product(token, sku) {
  const v = page("Loading…");
  try {
    const { status, data: item } = await api("product", `/api/products?sku=${encodeURIComponent(sku)}`);
    if (token !== nav) return;
    if (status !== 200) { page("Not found", "No such product. It may have been retired."); return; }
    page(item.name);
    const top = el("div", "product");
    const info = el("div", "info");
    info.append(el("span", "sku", item.sku), priceTag(item));
    if (!item.in_stock) info.append(el("p", "badge out", "Out of stock"));
    else if (item.low_stock) info.append(el("p", "badge low", "Only a few left"));
    info.append(el("p", "", item.description));
    let qty = 1;
    const buy = el("div", "buy-row");
    const step = stepper(1, d => { qty = Math.max(1, Math.min(99, qty + d)); step.querySelector(".n").textContent = String(qty); }, item.name);
    buy.append(step, addButton(item, () => qty));
    info.append(buy);
    (item.offers || []).forEach(o => info.append(el("p", "chip offer", `${o.label}` + (o.ends_at ? ` · ends in ${plural(days(o.ends_at), "day")}` : ""))));
    top.append(picture(item, "big"), info);
    v.append(top);
    if (item.kind === "bundle") {
      const list = el("ul", "parts");
      let full = 0;
      item.components.forEach(c => {
        full += c.price * c.qty;
        const li = el("li"); li.append(`${c.qty} × `, link("#/p/" + encodeURIComponent(c.sku), c.name), el("span", "muted", ` ${rupees(c.price)} each`));
        list.append(li);
      });
      v.append(section("What's inside", list,
        el("p", "", `Bought separately: ${rupees(full)}. As a package: ${rupees(item.price)}. You save ${rupees(full - item.price)} (${Math.round((full - item.price) * 100 / full)}%).`),
        el("p", "muted small", "Add the same items one by one and the cart gives you this price by itself.")));
    } else if (item.packages?.length) {
      v.append(section("Also in these packages", grid(item.packages)));
    }
  } catch (e) { quiet(e); }
}

async function packagesPage(token) {
  const v = page("Packages", "Several items at one price. Some are made by hand; the rest are made by rules (a Party Pack for every cold brew flavour, a Brew Kit for every brewer...) and priced by one formula, then checked. Add the items separately and the cart applies the package price by itself.");
  try {
    const { data } = await api("bundles", "/api/bundles?limit=40");
    if (token !== nav) return;
    v.append(grid(data.items));
  } catch (e) { quiet(e); }
}

// --- cart page -----------------------------------------------------------------------------------------
function cartPage() {
  const v = page("Your cart");
  const layout = el("div", "cart-layout"), left = el("div", "cart-lines"), right = el("aside", "summary");
  right.setAttribute("aria-label", "Order summary");
  layout.append(left, right); v.append(layout);
  const bar = el("div", "phone-bar");
  v.append(bar);
  redraw.page = () => {
    const focus = document.activeElement?.dataset?.focus;
    drawLines(left); drawSummary(right, true); drawPhoneBar(bar);
    if (focus) document.querySelector(`[data-focus="${CSS.escape(focus)}"]`)?.focus();
  };
  redraw.page();
  if (lines().length && !state.quote) reprice();
}

function drawLines(box) {
  box.textContent = "";
  const skus = Object.keys(state.cart);
  if (!skus.length) {
    const empty = el("div", "callout");
    empty.append("Your cart is empty. ", link("#/", "Start shopping"), " or ", link("#/guide", "load a test cart"), ".");
    box.append(empty);
    return;
  }
  const priced = Object.fromEntries((state.quote?.lines || []).map(l => [l.sku, l]));
  const list = el("ul", "lines");
  skus.forEach(sku => {
    const l = state.cart[sku], p = priced[sku];
    const li = el("li", "line" + (state.pricing ? " pending" : ""));
    const name = el("div", "lname");
    name.append(link("#/p/" + encodeURIComponent(sku), l.name), el("span", "sku", ` ${sku} · ${rupees(l.price)} each`));
    const total = el("div", "ltotal");
    if (p && p.total_paise < p.unit_paise * p.qty) total.append(el("s", "mrp", rupees(p.unit_paise * p.qty)));
    total.append(el("strong", "", rupees(p ? p.total_paise : l.price * l.qty)));
    const remove = el("button", "remove", "Remove");
    remove.type = "button"; remove.dataset.focus = `remove-${sku}`; remove.onclick = () => setQty(sku, 0);
    li.append(picture({ sku, category: l.kind === "bundle" ? "bundle" : l.category }, "small"), name, total,
      stepper(l.qty, d => setQty(sku, l.qty + d), l.name), remove);
    if (p?.notes?.length) { const notes = el("div", "notes"); p.notes.forEach(n => notes.append(el("span", "chip", n))); li.append(notes); }
    list.append(li);
  });
  box.append(list);
  if (state.quote) box.append(shippingBar(state.quote));
  if (state.suggestions.length) {
    const s = el("div", "suggest");
    s.append(el("h2", "", "Complete a package"));
    state.suggestions.forEach(sg => {
      const row = el("p");
      const names = sg.missing.map(m => `${m.qty} × ${m.name} (${rupees(m.price_paise)})`).join(" and ");
      row.append(`Add ${names} to get the ${sg.name} price: save ${rupees(sg.saving_paise)}. `);
      const b = el("button", "ghost", "Add"); b.type = "button";
      b.onclick = () => sg.missing.forEach(m => add({ sku: m.sku, name: m.name, price: m.price_paise, kind: "product", category: m.category }, m.qty));
      row.append(b); s.append(row);
    });
    box.append(s);
  }
  const clear = el("button", "ghost small", "Empty the cart"); clear.type = "button";
  clear.onclick = () => { state.cart = {}; changed(); };
  box.append(clear);
}

function shippingBar(q) {
  const goods = q.subtotal_paise - q.offer_paise - q.coupon_paise;
  const box = el("div", "ship");
  const meter = el("meter"); meter.min = 0; meter.max = FREE_SHIPPING_ABOVE + 1; meter.value = Math.min(goods, FREE_SHIPPING_ABOVE + 1);
  meter.setAttribute("aria-label", "Towards free shipping");
  box.append(el("span", "", goods > FREE_SHIPPING_ABOVE ? "Free shipping on this order." : `Add ${rupees(FREE_SHIPPING_ABOVE + 1 - goods)} more for free shipping (orders above ₹499).`), meter);
  return box;
}

function drawSummary(box, withCheckout) {
  box.textContent = "";
  box.classList.toggle("pending", state.pricing);
  box.append(el("h2", "", "Summary"));
  const form = el("form", "coupon-form");
  const input = el("input"); input.type = "text"; input.id = "coupon"; input.value = state.coupon; input.placeholder = "Coupon code";
  input.maxLength = 30; input.autocomplete = "off"; input.setAttribute("aria-label", "Coupon code"); input.dataset.focus = "coupon";
  const apply = el("button", "ghost", state.coupon ? "Update" : "Apply"); apply.type = "submit";
  form.append(input, apply);
  form.onsubmit = e => { e.preventDefault(); state.coupon = input.value.trim().toUpperCase(); changed(); };
  box.append(form);
  const chips = el("p", "codes");
  chips.append(el("span", "muted small", "Try a code: "));
  DEMO_CODES.forEach(code => { const b = el("button", "code" + (code === state.coupon ? " on" : ""), code); b.type = "button"; b.dataset.focus = "code-" + code; b.onclick = () => { state.coupon = code === state.coupon ? "" : code; changed(); }; chips.append(b); });
  box.append(chips);
  const q = state.quote;
  if (state.error) box.append(el("p", "note bad", state.error));
  if (!q) { box.append(el("p", "muted", lines().length ? "Working out your price…" : "Add something to see the price.")); return; }
  if (q.deals.length) {
    const deals = el("ul", "deals");
    q.deals.forEach(d => { const li = el("li"); li.append(el("span", "", d.label + (d.times > 1 && d.kind !== "percent" ? ` × ${d.times}` : "")), el("span", "save", rupees(-d.saving_paise))); deals.append(li); });
    box.append(el("h3", "", "Offers applied automatically"), deals);
  }
  const t = el("dl", "totals");
  const row = (k, v, cls) => t.append(el("dt", cls, k), el("dd", cls, v));
  row("Items", rupees(q.subtotal_paise));
  if (q.offer_paise) row("Offers", rupees(-q.offer_paise), "save");
  if (q.coupon_paise) row(`Coupon ${q.coupon_code}`, rupees(-q.coupon_paise), "save");
  row("Shipping", q.shipping_paise ? rupees(q.shipping_paise) : "Free");
  if (q.cod_fee_paise) row("Cash on delivery fee", rupees(q.cod_fee_paise));
  row("Total", rupees(q.total_paise), "grand");
  box.append(t);
  q.problems.forEach(p => box.append(el("p", "note warn", p.message)));
  q.notices.forEach(n => box.append(el("p", "note info", n.message)));
  const pay = el("fieldset", "payment");
  pay.append(el("legend", "", "Payment"));
  [["prepaid", "Pay online (UPI, card, net banking)"], ["cod", "Cash on delivery (₹40, up to ₹2,000)"]].forEach(([value, text]) => {
    const label = el("label"), radio = el("input");
    radio.type = "radio"; radio.name = "payment"; radio.value = value; radio.checked = state.payment === value; radio.dataset.focus = "pay-" + value;
    radio.onchange = () => { state.payment = value; changed(); };
    label.append(radio, " " + text); pay.append(label);
  });
  box.append(pay);
  if (withCheckout) {
    const go = link("#/checkout", "Go to checkout", "buy");
    if (q.problems.length || state.pricing) { go.classList.add("disabled"); go.setAttribute("aria-disabled", "true"); go.removeAttribute("href"); }
    box.append(go);
  }
}

function drawPhoneBar(bar) {
  bar.textContent = "";
  bar.hidden = !state.quote;
  if (!state.quote) return;
  bar.append(el("span", "", `${plural(units(), "item")} · ` + (state.pricing ? "updating…" : rupees(state.quote.total_paise))));
  if (!state.quote.problems.length && !state.pricing) bar.append(link("#/checkout", "Checkout", "buy"));
}

// --- checkout and receipt --------------------------------------------------------------------------------
function checkoutPage() {
  const v = page("Checkout");
  if (!lines().length) { v.append(el("p", "callout", "Your cart is empty.")); return; }
  const layout = el("div", "cart-layout"), left = el("form", "checkout"), right = el("aside", "summary");
  layout.append(left, right); v.append(layout);
  const who = el("label", "field");
  const input = el("input"); input.type = "text"; input.id = "customer"; input.required = true; input.maxLength = 64;
  input.autocomplete = "email"; input.placeholder = "you@example.com or 98xxxxxxxx"; input.value = state.customer;
  input.oninput = () => { state.customer = input.value.trim(); save(); };
  input.onchange = () => reprice();   // once-per-customer coupons depend on who is buying
  who.append("Email or phone", input);
  const result = el("p", "note"); result.setAttribute("aria-live", "polite");
  const place = el("button", "buy", "Place order"); place.type = "submit";
  left.append(who, el("p", "muted small", "Demo shop: no payment is taken. Your email or phone is only used to apply once-per-customer coupons."), place, result);
  left.onsubmit = e => { e.preventDefault(); placeOrder(place, result); };
  const items = el("ul", "mini");
  redraw.page = () => {
    items.textContent = "";
    (state.quote?.lines || []).forEach(l => { const li = el("li"); li.append(el("span", "", `${l.qty} × ${l.name}`), el("span", "", rupees(l.total_paise))); items.append(li); });
    drawSummary(right, false);
    right.prepend(items);
    place.disabled = !state.quote || state.quote.problems.length > 0 || state.pricing;
  };
  redraw.page();
  reprice();
}

async function placeOrder(button, result) {
  if (!/^[A-Za-z0-9@._+-]{3,64}$/.test(state.customer)) { result.className = "note bad"; result.textContent = "Enter an email or phone number (letters, digits and @._+- only)."; return; }
  button.disabled = true; result.className = "note"; result.textContent = "Placing your order…";
  state.checkoutKey = state.checkoutKey || crypto.randomUUID();   // the same key on a retry: never two orders
  try {
    const { status, data } = await api("order", "/api/orders", { lines: lines(), coupon: state.coupon, payment: state.payment,
      customer_id: state.customer, idempotency_key: state.checkoutKey, expected_total_paise: state.quote?.total_paise });
    if (status === 201 || status === 200) {
      state.cart = {}; state.checkoutKey = null; state.quote = null; state.coupon = ""; save(); drawCount();
      state.lastOrder = data.order;   // the receipt shows this, so it never depends on which server copy answers next
      location.hash = `#/order/${data.order.id}`;
      return;
    }
    result.className = "note bad";
    result.textContent = data.error?.message || "The order could not be placed.";
    if (data.error?.quote) { state.quote = data.error.quote; redraw(); }
    if (data.error?.code === "price_changed") result.textContent += ` New total: ${rupees(data.error.quote.total_paise)}. Press Place order again to accept it.`;
    state.checkoutKey = null;
  } catch (e) {
    result.className = "note bad";
    result.textContent = "No answer from the shop. Press again: the same order key is sent, so you cannot be charged twice.";
  } finally { button.disabled = false; }
}

async function orderPage(token, id) {
  const v = page("Thank you");
  try {
    let o = state.lastOrder?.id === id ? state.lastOrder : null;
    if (!o) {
      const { status, data } = await api("receipt", `/api/orders?id=${encodeURIComponent(id)}`);
      if (token !== nav) return;
      if (status !== 200) { v.append(el("p", "callout", "No such order on this server. On the hosted demo each server copy keeps its own orders.")); return; }
      o = data.order;
    }
    v.append(el("p", "note ok", `Order ${o.id} is placed: ${rupees(o.total_paise)}, ${o.payment === "cod" ? "cash on delivery" : "paid online"}.`));
    const list = el("ul", "lines receipt");
    o.lines.forEach(l => {
      const li = el("li", "line");
      li.append(el("div", "lname", `${l.qty} × ${l.name}`), el("div", "ltotal", rupees(l.total_paise)));
      if (l.notes) li.append(el("div", "notes", l.notes));
      list.append(li);
    });
    const t = el("dl", "totals");
    const row = (k, val, cls) => t.append(el("dt", cls, k), el("dd", cls, val));
    row("Items", rupees(o.subtotal_paise));
    if (o.offer_paise) row("Offers", rupees(-o.offer_paise), "save");
    if (o.coupon_paise) row(`Coupon ${o.coupon_code}`, rupees(-o.coupon_paise), "save");
    row("Shipping", o.shipping_paise ? rupees(o.shipping_paise) : "Free");
    if (o.cod_fee_paise) row("Cash on delivery fee", rupees(o.cod_fee_paise));
    row("Total", rupees(o.total_paise), "grand");
    v.append(list, t, link("#/", "Continue shopping", "ghost"));
  } catch (e) { quiet(e); }
}

// --- how to test ------------------------------------------------------------------------------------------
async function guidePage(token) {
  const v = page("How to test this shop", "Everything here runs against the live server. Load a test cart with one click and compare the total with the answer worked out by hand, or press Run all checks to do all of them at once.");
  const run = el("button", "buy wide", "Run all checks"); run.type = "button";
  const report = el("div", "report"); report.setAttribute("aria-live", "polite");
  v.append(run, report);
  v.append(section("Search for these", searches()));
  v.append(section("Coupon codes to try", codesTable()));
  const groups = el("div");
  v.append(section("Test carts, with the answers", el("p", "muted small", "Load one: it replaces your cart (and coupon), then opens the cart page."), groups));
  v.append(section("Other things to try", tips()));
  const { data } = await api("scenarios", "/api/scenarios");
  if (token !== nav) return;
  let last = null, list = null;
  data.items.forEach(s => {
    if (s.group !== last) { groups.append(el("h3", "", s.group)); list = el("ul", "scenarios"); groups.append(list); last = s.group; }
    const li = el("li", "scenario");
    const head = el("div", "s-head");
    head.append(el("strong", "", s.title), el("span", "expect", `Expected: ${rupees(s.expect.total_paise)}`));
    const load = el("button", "ghost", "Load this cart"); load.type = "button";
    load.onclick = () => loadScenario(s);
    li.append(head, el("p", "small", s.why), load);
    list.append(li);
  });
  run.onclick = () => runChecks(data.items, report, run);
}

function loadScenario(s) {
  state.cart = {};
  s.lines.forEach(l => { state.cart[l.sku] = { qty: l.qty, name: l.sku, price: 0, kind: l.sku.startsWith("PK-") ? "bundle" : "product", category: "" }; });
  state.coupon = s.coupon || ""; state.payment = s.payment || "prepaid";
  changed();
  // Names and prices for the cart page come from the catalog.
  Promise.all(s.lines.map(l => api("name:" + l.sku, `/api/products?sku=${encodeURIComponent(l.sku)}`))).then(found => {
    found.forEach(({ data }) => { if (state.cart[data.sku]) Object.assign(state.cart[data.sku], { name: data.name, price: data.price, category: data.category }); });
    save(); redraw();
  }).catch(() => {});
  location.hash = "#/cart";
}

function compare(s, q) {
  const wrong = [];
  for (const [key, value] of Object.entries(s.expect)) {
    if (key === "problem") { if (!q.problems.some(p => p.code === value)) wrong.push(`problem ${value} expected`); }
    else if (key === "notice") { if (!q.notices.some(n => n.code === value)) wrong.push(`notice ${value} expected`); }
    else if (q[key] !== value) wrong.push(`${key}: expected ${value}, got ${q[key]}`);
  }
  if (!("problem" in s.expect) && q.problems.length) wrong.push("unexpected problem: " + q.problems.map(p => p.code).join(", "));
  return wrong;
}

async function runChecks(scenarios, report, button) {
  button.disabled = true; report.textContent = "Running…";
  const started = performance.now(), rows = [];
  const results = await Promise.all(scenarios.map(s => api("check:" + s.id, "/api/price", { lines: s.lines, coupon: s.coupon, payment: s.payment || "prepaid" })
    .then(r => ({ s, r })).catch(e => ({ s, error: String(e) }))));
  results.forEach(({ s, r, error }) => {
    const wrong = error ? [error] : r.status !== 200 ? [`HTTP ${r.status}`] : compare(s, r.data);
    rows.push({ ok: !wrong.length, title: s.title, detail: wrong.length ? wrong.join("; ") : `${rupees(r.data.total_paise)} as expected`, ms: r?.ms });
  });
  try {
    const { data } = await api("selfcheck", "/api/selfcheck");
    const p = data.packages;
    rows.push({ ok: !p.problems.length, title: `Every package recomputed (${p.checked})`, detail: p.problems.length ? p.problems.slice(0, 3).join("; ") : "price formula, at least the rule's discount, ends in 9, cheaper than its items with any offer, no duplicates" });
  } catch (e) { rows.push({ ok: false, title: "Package checks", detail: String(e) }); }
  rows.push(await doubleClick());
  report.textContent = "";
  const passed = rows.filter(r => r.ok === true).length, skipped = rows.filter(r => r.ok === null).length;
  const ms = rows.map(r => r.ms).filter(x => x != null).sort((a, b) => a - b);
  report.append(el("p", passed + skipped === rows.length ? "note ok" : "note bad",
    `${passed} of ${rows.length - skipped} checks passed` + (skipped ? ` (${skipped} not possible on this hosting, explained below)` : "") +
    ` in ${Math.round(performance.now() - started)} ms` + (ms.length ? ` (server work per cart: typically ${ms[Math.floor(ms.length / 2)]} ms).` : ".")));
  const table = el("ul", "results");
  rows.forEach(r => {
    const li = el("li", r.ok === true ? "pass" : r.ok === null ? "skip" : "fail");
    li.append(el("strong", "", (r.ok === true ? "✓ " : r.ok === null ? "– " : "✗ ") + r.title), el("span", "small", " " + r.detail));
    table.append(li);
  });
  report.append(table);
  button.disabled = false;
}

async function doubleClick() {
  // Two identical checkouts sent at the same moment with the same key must make one order.
  const title = "A double-clicked checkout makes one order";
  const body = { lines: [{ sku: "CB-CLS-6", qty: 1 }], customer_id: "selfcheck@example.com", payment: "prepaid", idempotency_key: crypto.randomUUID() };
  try {
    const [a, b] = await Promise.all([api("dbl:1", "/api/orders", body), api("dbl:2", "/api/orders", body)]);
    const first = a.status === 201 ? a : b;
    if (a.copy === b.copy) {
      const ids = new Set([a.data.order?.id, b.data.order?.id]);
      const ok = ids.size === 1 && !ids.has(undefined) && [a.status, b.status].sort().join() === "200,201";
      return { ok, title, detail: ok ? `both answers name ${[...ids][0]}; one created it (201), the other was told it already exists (200)` : `got ${a.status} and ${b.status}` };
    }
    // The two clicks reached two copies of the demo server, and on this free hosting every copy has its
    // own database. Send the same checkout again until it reaches the copy that took the order: that
    // copy must answer "already placed" with the same order number.
    for (let i = 0; i < 12; i++) {
      const again = await api("dbl:again" + i, "/api/orders", body);
      if (again.copy === first.copy) {
        const ok = again.status === 200 && again.data.replayed && again.data.order?.id === first.data.order?.id;
        return { ok, title, detail: ok ? `the two clicks reached two separate demo copies (each has its own database here; a real shop shares one), so the check was repeated on the copy that took order ${first.data.order.id}: it answered "already placed" with the same order` : `the copy that took the order answered ${again.status}` };
      }
    }
    return { ok: null, title, detail: "the two clicks reached two separate demo copies, each with its own database on this hosting, and a repeat never reached the first copy again. With one shared database, as in production, this cannot happen; the automated tests prove it with real threads" };
  } catch (e) { return { ok: false, title: "Double-click check", detail: String(e) }; }
}

function searches() {
  const ul = el("ul", "plain");
  [["hazelnut", "two of our own items first, then the wider catalog"], ["kit", "the Brew Kits made by rule"], ["party", "every Party Pack"],
   ["decaf", "beans and instant"], ["CB-", "search by SKU"], ["IN-00", "a SKU prefix in the wider catalog (thousands of items, paged)"],
   ["french press", "two words"], ["xyzzy", "nothing found, with suggestions"]].forEach(([q, what]) => {
    const li = el("li"); li.append(link(`#/search?q=${encodeURIComponent(q)}`, q), el("span", "muted", `: ${what}`)); ul.append(li);
  });
  return ul;
}

function codesTable() {
  const rows = [["BREW15", "15% off orders above ₹499, once per customer, not with other offers. The cart uses it only where it beats the offers."],
    ["FLAT100", "₹100 off orders above ₹999. Adds to offers."], ["BUNDLE10", "10% off packages (up to ₹300), including items that formed a package in the cart."],
    ["BEANS20", "20% off coffee beans (up to ₹500), not with other offers: it replaces Beans Fest on the beans."],
    ["LAUNCH50", "₹50 off, once per customer, limited uses."], ["DIWALI10", "Expired: shows the error."], ["SOON25", "Not started yet: shows the error."],
    ["FIRST10", "Used up by its first 10 customers: shows the error."], ["NOSUCH", "Does not exist."]];
  const table = el("table", "codes-table");
  const head = el("tr"); head.append(el("th", "", "Code"), el("th", "", "What it does")); table.append(head);
  rows.forEach(([code, what]) => { const tr = el("tr"); tr.append(el("td", "mono", code), el("td", "", what)); table.append(tr); });
  return table;
}

function tips() {
  const ul = el("ul", "plain");
  const item = (text, href, label) => { const li = el("li", "", text); if (href) { li.append(" "); li.append(link(href, label)); } ul.append(li); };
  item("An out-of-stock item cannot be added:", "#/p/AC-SCL-01", "Coffee Scale");
  item("Only a few left:", "#/p/AC-GRND-01", "Hand Grinder");
  item("Add one Hazelnut 6-pack: the cart suggests the Classic to complete the Cold Brew Duo.", "#/p/CB-HZL-6", "Hazelnut Cold Brew");
  item("Gear Fest is announced but not running yet, and the Monsoon Sale has ended: neither changes a price.", "#/c/brewers", "Brewers");
  item("Up to 99 of one item and 50 different items per order; the server refuses more.");
  item("Press Place order twice quickly, or refresh during checkout: the same order key is sent, so one order is made.");
  item("Cash on delivery stops above ₹2,000 and adds ₹40.");
  item("On a phone: the cart is one tap away in the header, and the total stays at the bottom of the cart page.");
  return ul;
}

// --- routing ----------------------------------------------------------------------------------------------
const ROUTES = [
  [/^#?\/?$/, home], [/^#\/c\/([\w-]+)$/, category], [/^#\/search\?q=(.*)$/, search], [/^#\/p\/([^/]+)$/, product],
  [/^#\/packages$/, packagesPage], [/^#\/cart$/, cartPage], [/^#\/checkout$/, checkoutPage], [/^#\/order\/([\w-]+)$/, orderPage],
  [/^#\/guide$/, guidePage],
];

function route() {
  const hash = location.hash || "#/", token = ++nav;
  redraw.page = null;
  if (!hash.startsWith("#/search")) $("q").value = "";
  if (hash === "#/cart") $("toast").hidden = true;   // already where the toast's link goes
  document.querySelectorAll("#menu a").forEach(a => a.classList.toggle("on", a.getAttribute("href") === hash));
  for (const [pattern, view] of ROUTES) {
    const m = hash.match(pattern);
    if (m) {
      const args = m.slice(1).map(decode);   // a broken %-escape in a pasted link must not break the page
      Promise.resolve(view(token, ...args)).catch(e => {
        if (e.name === "AbortError" || token !== nav) return;
        if (e.name === "ServerDown" || e instanceof TypeError) serverDown(e instanceof TypeError ? new ServerDown("no answer") : e);
        else page("Something went wrong", "Please reload the page.");
      });
      window.scrollTo(0, 0);
      $("view").focus({ preventScroll: true });
      return;
    }
  }
  page("Not found", "No such page.");
}

const typed = debounce(text => { if (text) location.hash = `#/search?q=${encodeURIComponent(text)}`; }, 250);
$("q").addEventListener("input", e => typed(e.target.value.trim()));
$("search-form").addEventListener("submit", e => { e.preventDefault(); const t = $("q").value.trim(); if (t) location.hash = `#/search?q=${encodeURIComponent(t)}`; });
window.addEventListener("hashchange", route);

async function start() {
  drawCount();
  try {
    const [cats, offers] = await Promise.all([api("categories", "/api/categories"), api("offers", "/api/offers")]);
    if (cats.status === 200) state.categories = cats.data.items;
    if (offers.status === 200) state.offers = offers.data;
    const menu = $("menu"), packs = menu.querySelector('a[href="#/packages"]');
    state.categories.forEach(c => menu.insertBefore(link(`#/c/${c.id}`, c.name), packs));
  } catch (e) {
    if (e.name === "ServerDown" || e instanceof TypeError) { serverDown(e instanceof TypeError ? new ServerDown("no answer") : e); return; }
  }
  route();
  if (lines().length) reprice();
}
start();
