// Daily Brew cart page. Plain JS. Text goes in through textContent, never as HTML.
// No-lag rules: searches and price checks wait for a pause in typing, and every newer request cancels
// the older one, so a slow answer can never overwrite a newer one.
const $ = id => document.getElementById(id);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
const rupees = p => "₹" + (Math.floor(p / 100)).toLocaleString("en-IN") + (p % 100 ? "." + String(p % 100).padStart(2, "0") : "");
const STORE = "daily-brew-cart";

let cart = JSON.parse(localStorage.getItem(STORE) || "{}");   // sku -> {qty, name, price}
let quote = null, checkoutKey = null, next = null, query = "";
const inflight = {};                                           // name -> AbortController

// --- requests that cancel their own older copies -----------------------------------------------------
async function api(name, path, body) {
  inflight[name]?.abort();
  const control = new AbortController();
  inflight[name] = control;
  const res = await fetch(path, body === undefined ? { signal: control.signal }
    : { method: "POST", signal: control.signal, headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
  const timing = res.headers.get("server-timing");
  if (timing) $("timing").textContent = `Last ${name} request: server work ${timing.split("dur=")[1]} ms`;
  return { status: res.status, data: await res.json() };
}

function debounce(fn, ms) { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; }

// --- catalog -----------------------------------------------------------------------------------------
function card(item) {
  const li = el("li", "card");
  const badges = el("div", "badges");
  if (item.kind === "bundle") badges.append(el("span", "badge pack", "package"));
  if (!item.in_stock) badges.append(el("span", "badge out", "out of stock"));
  else if (item.low_stock) badges.append(el("span", "badge low", "only a few left"));
  const price = el("div", "price", rupees(item.price));
  if (item.mrp > item.price) price.append(el("span", "mrp", rupees(item.mrp)));
  li.append(badges, el("div", "name", item.name), el("div", "sku", item.sku), price);
  if (item.kind === "bundle") li.append(el("div", "muted small", "Contains " + item.components.map(c => `${c.qty} × ${c.sku}`).join(", ")));
  const add = el("button", "add", item.in_stock ? "Add to cart" : "Out of stock");
  add.type = "button"; add.disabled = !item.in_stock;
  add.onclick = () => change(item.sku, +1, item);
  li.append(add);
  return li;
}

async function search(more = false) {
  try {
    const params = new URLSearchParams({ q: query, limit: 24, after: more ? next || "" : "" });
    const started = performance.now();
    const { data } = await api("search", "/api/products?" + params);
    if (!more) $("results").textContent = "";
    data.items.forEach(i => $("results").append(card(i)));
    next = data.next;
    $("more").hidden = data.items.length < 24;
    $("results-title").textContent = query ? `Results for "${query}"` : "Products";
    $("status").textContent = data.items.length || more ? `Found in ${Math.round(performance.now() - started)} ms` : "Nothing found.";
  } catch (e) { if (e.name !== "AbortError") $("status").textContent = "Could not load products."; }
}

// --- cart --------------------------------------------------------------------------------------------
function change(sku, delta, item) {
  const line = cart[sku] || { qty: 0, name: item?.name || sku, price: item?.price || 0 };
  line.qty = Math.max(0, Math.min(99, line.qty + delta));
  if (line.qty) cart[sku] = line; else delete cart[sku];
  checkoutKey = null;  // a different cart is a different checkout
  save(); drawCart(); reprice();
}

function save() { localStorage.setItem(STORE, JSON.stringify(cart)); }
function lines() { return Object.entries(cart).map(([sku, l]) => ({ sku, qty: l.qty })); }
function payment() { return document.querySelector("input[name=payment]:checked").value; }
function coupon() { return $("coupon").value.trim(); }

function drawCart() {
  const list = $("lines"); list.textContent = "";
  const priced = Object.fromEntries((quote?.lines || []).map(l => [l.sku, l]));
  const skus = Object.keys(cart);
  $("empty").hidden = skus.length > 0;
  $("count").textContent = skus.length ? `(${skus.reduce((n, s) => n + cart[s].qty, 0)} items)` : "";
  skus.forEach(sku => {
    const l = cart[sku], p = priced[sku];
    const li = el("li");
    const qty = el("span", "qty");
    const minus = el("button", "", "−"), plus = el("button", "", "+");
    minus.type = plus.type = "button";
    minus.setAttribute("aria-label", `One less ${l.name}`); plus.setAttribute("aria-label", `One more ${l.name}`);
    minus.onclick = () => change(sku, -1); plus.onclick = () => change(sku, +1);
    qty.append(minus, el("span", "", String(l.qty)), plus);
    li.append(el("span", "lname", l.name), el("span", "ltotal", rupees(p ? p.total_paise : l.price * l.qty)), qty);
    if (p && p.notes.length) li.append(el("span", "lnote", p.notes.join(" · ")));
    list.append(li);
  });
  $("buy").disabled = !skus.length;
}

function drawJump() {  // phones: a bar at the bottom with the cart's size and total
  const items = Object.values(cart).reduce((n, l) => n + l.qty, 0);
  $("jump").hidden = !items;
  $("jump").textContent = `View cart · ${items} item${items === 1 ? "" : "s"}` + (quote ? ` · ${rupees(quote.total_paise)}` : "");
}

function drawTotals() {
  const t = $("totals"); t.textContent = "";
  $("problems").textContent = "";
  drawJump();
  if (!quote) return;
  const row = (k, v, cls) => { t.append(el("dt", cls, k), el("dd", cls, v)); };
  row("Subtotal", rupees(quote.subtotal_paise));
  if (quote.offer_paise) row("Offers", "−" + rupees(quote.offer_paise), "save");
  if (quote.coupon_paise) row(`Coupon ${quote.coupon_code}`, "−" + rupees(quote.coupon_paise), "save");
  row("Shipping", quote.shipping_paise ? rupees(quote.shipping_paise) : "Free");
  if (quote.cod_fee_paise) row("Cash on delivery fee", rupees(quote.cod_fee_paise));
  row("Total", rupees(quote.total_paise), "grand");
  quote.problems.forEach(p => $("problems").append(el("li", "", p.message)));
}

const reprice = debounce(async () => {
  if (!Object.keys(cart).length) { quote = null; drawTotals(); return; }
  try {
    const { status, data } = await api("price", "/api/price", { lines: lines(), coupon: coupon(), payment: payment(), customer_id: $("customer").value.trim() || undefined });
    if (status === 200) { quote = data; }
    else if (data.error?.code === "unknown_sku") { (data.error.skus || []).forEach(s => delete cart[s]); save(); return reprice(); }
    else { quote = null; $("problems").textContent = ""; $("problems").append(el("li", "", data.error?.message || "Could not price the cart.")); }
    drawCart(); drawTotals();
  } catch (e) { if (e.name !== "AbortError") $("result").textContent = "Could not reach the shop. Please try again."; }
}, 150);

// --- checkout ----------------------------------------------------------------------------------------
async function buy() {
  const result = $("result");
  result.className = "note"; result.textContent = "Placing your order…";
  $("buy").disabled = true;
  checkoutKey = checkoutKey || crypto.randomUUID();  // the same key on a retry: never two orders
  try {
    const { status, data } = await api("order", "/api/orders", {
      lines: lines(), coupon: coupon(), payment: payment(), customer_id: $("customer").value.trim(),
      idempotency_key: checkoutKey, expected_total_paise: quote?.total_paise });
    if (status === 201 || status === 200) {
      result.className = "note ok";
      result.textContent = `Order ${data.order.id} placed: ${rupees(data.order.total_paise)}.` + (data.replayed ? " (already placed, not charged twice)" : "");
      cart = {}; save(); checkoutKey = null; quote = null; drawCart(); drawTotals(); search();
      return;
    }
    result.className = "note bad";
    result.textContent = data.error?.message || "The order could not be placed.";
    if (data.error?.quote) { quote = data.error.quote; drawCart(); drawTotals(); }
    if (status !== 200 && status !== 201) checkoutKey = null;  // the cart has to change before a new attempt
  } catch (e) {
    result.className = "note bad";
    result.textContent = "No answer from the shop. Press again: the same order key is reused, so you cannot be charged twice.";
  } finally { $("buy").disabled = !Object.keys(cart).length; }
}

// --- wiring ------------------------------------------------------------------------------------------
$("q").addEventListener("input", debounce(e => { query = e.target.value.trim(); search(); }, 200));
$("more").onclick = () => search(true);
$("coupon-form").addEventListener("submit", e => { e.preventDefault(); checkoutKey = null; reprice(); });
document.querySelectorAll("input[name=payment]").forEach(r => r.addEventListener("change", () => { checkoutKey = null; reprice(); }));
$("customer").addEventListener("change", reprice);
$("buy").onclick = buy;

api("bundles", "/api/bundles?limit=6").then(({ data }) => data.items.forEach(i => $("bundles").append(card(i)))).catch(() => {});
search();
drawCart(); reprice();
