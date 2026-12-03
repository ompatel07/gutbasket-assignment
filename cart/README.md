# Daily Brew cart: a demo shop with packages, offers, coupon codes and many orders at once

The task from the interview: handle many orders with coupon codes and package buying across SKUs,
without the cart lagging or the backend slowing down. This folder is a complete demo shop and
checkout: product pages, a cart page, checkout and receipts; packages made by hand and by rules;
automatic offers with start and end dates; coupon codes; a JSON API; and a load test that proves
speed and correctness. It shares nothing with Part B (the chatbot) except the brand's real prices
and offers from the knowledge base. For the client's Shopify store, see **[SHOPIFY.md](SHOPIFY.md)**.
For how it works and how it was tested, in plain words, see **[SUMMARY.md](SUMMARY.md)**.

## Run it in under 5 minutes

Python 3.10+, standard library only (no installs).

```bash
python cart/dev_server.py              # the shop on http://localhost:8001 (25 own items + 20,000 generated SKUs)
python -m pytest -q cart/tests         # 246 tests, about 30 seconds, including real concurrency, brute force and attacks
python cart/peak.py                    # the hardest test: 5 lakh SKUs, a flash sale, a ramp past the limit (about 15 minutes)
python cart/loadtest.py                # 1 lakh SKUs and 10,000 orders at once (about 2 minutes)
python cart/dev_server.py --size 100000   # the shop on a catalog of 1 lakh SKUs
```

If the shop was run before an update, delete `cart/data/*.db` first: tables are created, never altered.

## How to test it

Open **http://localhost:8001/#/guide** (the "How to test" link in the menu). It has:

- **Run all checks:** prices 28 test carts through the live API and compares each total with the
  answer worked out by hand (`shop/scenarios.py`, each with its sum), recomputes every package, and
  sends a double-clicked checkout to show it makes one order. 30 of 30 pass.
- **Test carts with the answers:** load any of them into the cart with one click and see the same
  numbers on the cart page.
- **What to search** and **which coupon codes to try**, with what each should do.

The short version:

| Try this | You should see |
|---|---|
| 3 × Instant Coffee 100 g | One jar free: ₹498 for goods, plus ₹49 shipping (₹498 is not above ₹499) = **₹547** |
| Classic + Hazelnut cold brew, added separately | The Cold Brew Duo price by itself: **₹1,050** (save ₹90), and the cart suggested the Classic when only the Hazelnut was in it |
| 5 × Hazelnut cold brew | Any 3 for ₹1,499 **and** a Party Pack of 2: **₹2,578**. The cart picks the best mix, not the biggest offer |
| French Press + Medium Roast beans | The rule-made French Press Brew Kit: **₹1,369** |
| 2 × Hazelnut with **BREW15** | BREW15 beats the Party Pack, so the coupon is used: **₹1,020** |
| 3 × Hazelnut with **BREW15** | Any 3 for ₹1,499 beats BREW15, so the offer stays and the cart explains: **₹1,499** |
| 2 × Dark Roast + 3 jars with **BEANS20** | BEANS20 on the beans, buy 2 get 1 on the jars: **₹1,136.40** |
| **DIWALI10**, **SOON25**, **FIRST10**, **NOSUCH** | Expired, not started, used up, unknown: each explained |
| Coffee Scale | Out of stock: cannot be added |

## What it handles

| Thing | Rules |
|---|---|
| SKUs | Products by SKU (`CB-CLS-6`, `IN-000123`): price and MRP, stock, description, active or retired. The shop's own range (25 items: the knowledge base's items plus labelled samples) is listed first; 20,000 to 1 lakh generated SKUs prove speed |
| Packages | Several SKUs at one price. No stock of their own: buying one takes stock from each component, so a package and a single item can never both sell the last unit |
| Packages made by rules | `shop/packages.py`: a Party Pack for every cold brew flavour, a Brew Kit for every brewer, a Tasting Box, and so on. One price formula: items' total less the rule's discount, rounded down to a price ending in 9, and always below the items with today's or announced offers. Stable SKUs, repriced when prices change, switched off when an item is retired, and checked |
| Auto-bundling | Items bought separately that make up a package get the package price by themselves; the cart suggests the one or two items that would complete a package |
| Automatic offers | Buy X get Y (the cheapest units free), any N for a fixed price, a percentage off a category or SKUs. Each has start and end dates: running, announced (shown, not applied) and ended |
| Best mix | Each unit gets at most one automatic offer, and the cart picks the mix that saves the most: an exact search, checked against trying every assignment on 2,000 random carts |
| Coupon codes | Percent (with a cap) or flat; order above a minimum; everything, a category, listed SKUs or packages; start and end dates; total uses; uses per customer; combines with offers or not. One that does not combine is tried three ways and the cheapest valid total is charged; if the offers alone are cheaper, the coupon is not used (and not used up) and the cart says why |
| Money | Whole paise everywhere; percentages round half up; a saving spread over lines adds up to the exact paise |
| Shipping and payment | Free above ₹499, else ₹49; cash on delivery up to ₹2,000 for ₹40 (from the Daily Brew knowledge base) |
| Limits | Up to 50 different items, 99 of each, 16 KB requests, per-visitor rate limits (checkout stricter) |

## How a price is decided

The same function prices the live cart and the checkout (`shop/pricing.py`, no database or clock):

1. **Clean the cart:** known SKUs, whole quantities, duplicates merged, limits.
2. **Automatic offers** (`shop/deals.py`): take the most expensive unit still undecided and try every
   way to use it (in each offer it fits, with every set of partner units, or in none), remembering the
   best answer for every cart state already seen. Interchangeable items are searched as one group.
   Past a fixed amount of work (about 20 ms) a simple rule takes over; ordinary carts never get there.
3. **The coupon,** on the units it may discount. One that does not combine with offers is tried
   (a) after the offers, on the units left; (b) with offers only where they beat it; (c) instead of
   any offer. The lowest total wins, shipping included.
4. **Shipping and the cash-on-delivery fee.**

Checkout runs the same steps again on fresh data and refuses if the total differs from what the page
showed (`price_changed`), so a customer is never charged a number they did not see.

## Results

<!-- LOADTEST:START -->
Measured 2026-12-03 on 8 CPU threads, Python 3.13.7, SQLite 3.50.4. Generated by `python cart/loadtest.py`; raw numbers in `results/loadtest.json`.

**Big catalog:** 100,000 SKUs, 1,014 packages and 508 coupons, built in 2.05 s (41.8 MB on disk).

| Operation (in process) | Count | Typical (p50) | p95 | p99 |
|---|---|---|---|---|
| Look up a SKU (no cache) | 10,000 | 0.03 ms | 0.05 ms | 0.09 ms |
| Search by name or SKU prefix | 2,000 | 0.29 ms | 4.1 ms | 5.51 ms |
| Price a cart of 1-20 items with packages and coupons | 5,000 | 0.46 ms | 1.11 ms | 1.82 ms |

**Many orders at once,** over HTTP: 4 server processes share one database file (like app servers behind a load balancer) and 200 clients send from 4 processes. Connections are opened, and every server warmed with one untimed quote per client, before the clock starts.

*A busy shop, at a steady pace* (300 cart updates and 100 checkouts a second, for 10 s each; time counted from when each request was due, so falling behind would show):

| Steady load | Requests | Response time p50 | p95 | p99 |
|---|---|---|---|---|
| Live cart quotes | 3,000 | 3.82 ms | 6.49 ms | 8.36 ms |
| Checkouts | 1,050 | 5.16 ms | 8.03 ms | 13.0 ms |

*Capacity: all 200 clients send without pause* (the waits here are mostly queueing: with every client always waiting, each one waits about clients ÷ throughput):

| Capacity | Requests | Per second | Response time p50 | p95 | p99 | Server work p50 | p95 |
|---|---|---|---|---|---|---|---|
| Live cart quotes | 10,000 | 2,521 | 65.66 ms | 209.55 ms | 319.58 ms | 8.0 ms | 31.4 ms |
| Checkouts (stock, coupons, retries) | 10,500 | 946 | 192.63 ms | 383.51 ms | 503.97 ms | 25.2 ms | 95.5 ms |

Response time is what a client waits, including queueing while every client sends at once; server work is the time the request spent in the cart code. A real shopper sends a request every few seconds, not continuously, so 200 non-stop clients stand for thousands of shoppers.

At full saturation the slowest checkouts (p99 503.97 ms) also wait for the database: SQLite lets one process write at a time, so with every client writing without pause some wait several turns. At the steady busy pace above that never builds up. On Postgres, orders for different SKUs write in parallel.

Checkout outcomes: 366 × 200, 6,620 × 201, 850 × 409 coupon_used_up, 394 × 409 out_of_stock, 1,264 × 422 cod_limit, 510 × 422 coupon_already_used, 21 × 422 coupon_minimum, 475 × 422 coupon_not_applicable. The refusals are the point: 20 hot SKUs had 50 units each, LAUNCH50 had 200 uses, BREW15 is once per customer, and 5% of checkouts were sent twice.

**Correctness after the run, checked in the database:**

- Stock below zero: **0**. SKUs where units sold ≠ stock taken: **0**.
- Coupons used beyond their limit: **0**. Once-per-customer coupons used twice: **0**. Coupon counts that differ from redemptions: **0**.
- Checkout keys that produced more than one order: **0** (7,397 orders for 7,397 successful keys).
- Orders whose total does not add up: **0**. Hot SKUs sold out exactly: 20 of 20.
<!-- LOADTEST:END -->

## How it stays correct when many people order at once

These are the rules that stop overselling and coupon abuse; each one has a test with real threads.

1. **The server prices the order again.** The page shows a live quote, but checkout recomputes it
   from the database. The page sends the total it showed; if it differs, the answer is
   `409 price_changed` with the new quote, never a silent charge.
2. **Check and change in one statement, inside one transaction.**
   `UPDATE products SET stock = stock - 2 WHERE sku = ? AND stock >= 2` either matches or does not. If
   two customers want the last unit, exactly one update succeeds. Coupons work the same way
   (`used_count < max_uses`). Stock, coupon and order are written together or not at all.
3. **SKUs are updated in sorted order,** so on a database with row locks two orders can never lock the
   same rows in opposite orders (no deadlocks).
4. **Every checkout carries an idempotency key.** A double click, a retry after a timeout or a flaky
   network returns the order that was already created, not a second one. The same key with a different
   cart is refused.
5. **The database checks it too:** `CHECK (stock >= 0)`, `CHECK (used_count <= max_uses)`, a unique
   key per checkout. If the code ever had a bug, the database would refuse the bad write.

## How it stays fast

| Where | What | Why it matters |
|---|---|---|
| Catalog | SKU lookups by primary key, the whole cart in one query (`WHERE sku IN (...)`), never one query per line | A 20-item cart costs one round trip |
| Catalog | Product details and "which packages contain this item" cached for 30 s in a bounded LRU; checkout always reads fresh | Live cart updates rarely touch the disk; stock and prices at checkout are exact |
| Offers | The best-mix search groups interchangeable items and stops after a fixed amount of work | Ten flavours of a jar cost 0.3 ms to plan, and no cart can make a quote slow |
| Search | Full-text index (FTS5) on name and SKU, results in the index's own order so a page reads about 24 matches; SKU prefixes as a range on the primary key; the shop's own range through its own index | A word in 1 lakh names takes 6 ms on 5 lakh SKUs (it took 103 ms when results were sorted by SKU) |
| Listing | Keyset pagination (`WHERE sku > last ORDER BY sku LIMIT 24`) | Page 1,000 is as fast as page 1; `OFFSET` would read every row before it |
| Checkout | Short transactions: everything slow (pricing, validation) happens before the lock | The lock is held for the writes only |
| Checkout | One writer per process queues in order, and the database lock is retried every fraction of a millisecond | SQLite's own wait backs off to 100 ms sleeps, which made the slowest orders wait seconds (see notes) |
| Database | Server processes copy SQLite's write-ahead log in the background and restart it when it gets long | Without it, constant reads stopped the log from ever restarting and checkouts collapsed at 300 a second on 5 lakh SKUs; with it, 300 a second had 11 ms for the slowest 1% (see notes) |
| Servers | Several server processes on one database, like app servers behind a load balancer | One Python process tops out early |
| Servers | Each process works on at most 8 requests at once; the rest wait their turn, and after 5 s get a quick "busy, try again" (503). Database connections are shared by the requests instead of one per visitor thread | Past the limit the shop slows down in order instead of falling over, and recovers as soon as the rush ends; memory stays near 100 MB per process (it reached 1.2 GB before, see notes) |
| Page | The cart changes on screen at once and the server's price follows; searches and price checks wait for a pause and cancel the older request | Typing and tapping never queue up requests, and a slow answer never overwrites a newer one |
| Page | The cart lives in the browser; the API is stateless | Any server can answer any request; nothing to sync |

## API

| Request | Purpose |
|---|---|
| `GET /api/categories` | The menu, with item counts |
| `GET /api/products?q=&category=&after=&limit=` | Search or browse: the shop's own range first (`featured`), matching packages, then the wider catalog one page at a time; `after` = last SKU of the previous page |
| `GET /api/products?sku=CB-HZL-6` | One product with the packages it is in and the offers on it, or one package with its contents |
| `GET /api/bundles?q=&limit=` | Packages |
| `GET /api/offers` | Offers running now and coming up, with dates |
| `POST /api/price` `{lines, coupon, customer_id, payment}` | Live quote: lines, offers applied, coupon, shipping, fees, problems (block checkout), notices (do not), package suggestions. No side effects |
| `POST /api/orders` `{lines, coupon, customer_id, payment, idempotency_key, expected_total_paise}` | Place the order. 201 created, 200 already placed (retry) |
| `GET /api/orders?id=ORD-...` | One order with its lines and the offers on each |
| `GET /api/scenarios`, `GET /api/selfcheck` | The test carts with their hand-worked answers; every package recomputed and checked |

Errors are `{"error": {"code", "message", ...}}` with stable codes: `out_of_stock` (with `available`),
`price_changed` (with the new quote), `coupon_used_up`, `coupon_already_used`, `coupon_minimum`,
`coupon_expired`, `coupon_not_started`, `coupon_not_applicable`, `cod_limit`, `qty_limit`,
`unknown_sku`, `idempotency_key_reused`, `rate_limited`. Status: 400 bad input, 409 conflicts, 422 rule
not met, 429 too many requests. Unexpected errors return 500 with no details. Every response has a
`Server-Timing` header with the time spent in the code.

## On Shopify

The client's site runs on Shopify. There the cart and checkout are Shopify's, so this engine is not
put in front of them. The rules move into the store: `python -m shop.shopify` writes the Admin API
mutations for the packages, offers and coupons, checked against the Admin API input types, with notes
where Shopify behaves differently. Mix and match, coupon caps and the best-mix search need a Shopify
Function; `shop/deals.py` is its logic and its tests are the test cases. The same rules then work in a
Liquid theme and in Hydrogen. Details, the plan and bundle checks to make on the client's store, and the
no-lag cart patterns for a custom theme: **[SHOPIFY.md](SHOPIFY.md)**.

## Design decisions

- **SQLite now, Postgres-ready.** SQLite needs no setup, so the whole thing runs and tests anywhere in
  seconds, and in WAL mode it handled several hundred orders a second here. The SQL is standard apart
  from the search table, and every write is a conditional statement inside a transaction, which is
  exactly how it works on Postgres. Moving means: `DATABASE_URL`, `%s` instead of `?`, `BEGIN` instead
  of `BEGIN IMMEDIATE`, a `tsvector` or trigram index for search, and dropping the in-process writer
  queue (Postgres row locks let orders for different SKUs run in parallel).
- **Integers for money,** because `0.1 + 0.2 != 0.3` in floating point and a shop cannot lose paise.
- **Packages hold no stock.** Storing package stock separately would let a package and its components
  oversell each other; deriving it from components cannot.
- **One offer per unit, best mix for the customer.** Stacking offers on the same unit makes prices hard
  to predict and easy to abuse; picking the biggest offer first is not always best (5 Hazelnut packs
  show it). An exact search with a brute-force test gives a price the shop can explain.
- **Packages come from rules and one formula,** so a new flavour gets its Party Pack without anyone
  typing a price, and every package can be checked automatically.
- **A coupon problem does not hide the price.** The live quote lists problems and still prices the
  cart; checkout refuses until the problem is gone. A coupon that would not help is not used up.
- **No framework.** The standard library keeps every line explainable; the API is a pure function
  (`App.handle`), so it can be put behind any production server.

## Production checklist

| Done here | Production would add |
|---|---|
| Transactions, conditional writes, database checks, idempotency keys | One shared Postgres for every server (see above), with a connection pooler |
| Server-side pricing in paise, price-change detection, best-mix offers | A payment provider and an order state machine (placed, paid, packed, shipped, cancelled) |
| Input limits, rate limits, errors without internals, strict content security policy | Rate limits and the product cache in Redis, shared by all servers |
| Several server processes on one database, measured | Several workers per machine behind a load balancer, autoscaling |
| 246 tests (pricing, offer search against brute force, packages, hand-worked carts, random carts, concurrency, attacks, search query plans, background checkpoints, API, HTTP, the Vercel entry point, Shopify export), a load test and a peak test with database checks | The load test in CI against a staging copy, alerts on p95 latency and on any oversell |
| Packages generated and checked; offers with dates | An admin tool for products, offers and coupons that reruns the package generator on every price change |

## On Vercel

Deploy this folder as its own Vercel project: **Root Directory `cart`**, framework **Other**, no
build command. `api/index.py` serves every `/api/*` path (`vercel.json` rewrites them) and `public/`
is the shop. Vercel's Python runtime calls the file's top-level `app` as a WSGI application, so that is
all the file exposes (`shop.http.wsgi`, standard library only); `tests/test_vercel.py` loads it the same
way. Catalog reads may be kept by Vercel's CDN for 30 seconds; prices, carts and orders never are.

The demo seeds `CATALOG_SIZE` SKUs (default 20,000) into `/tmp` on a cold start (about half a second),
so each running copy has its own stock and orders and they reset on redeploy: fine for showing the
shop, not a real one. An order's receipt link can say "no such order" if another copy answers. A real
deployment sets `DATABASE_URL` to Postgres so every copy shares one database.

## Files

| File | What |
|---|---|
| `shop/pricing.py` | The pricing engine: cart, offers applied, coupon tried three ways, shipping. Pure functions |
| `shop/deals.py` | The best mix of automatic offers: exact search, simple rule past a work limit |
| `shop/packages.py` | Package rules, the price formula, regenerating and repricing, the checks |
| `shop/orders.py` | Checkout: the transaction, idempotency, coupon redemption, package suggestions |
| `shop/catalog.py` | Lookups, cache, search, pagination, which packages contain an item |
| `shop/db.py`, `shop/schema.sql` | Connections, WAL, the writer queue, tables and checks |
| `shop/http.py` | The API, validation, rate limits, the HTTP handler |
| `shop/seed.py` | The demo shop: the knowledge base's items, labelled samples, offers, coupons, generated SKUs |
| `shop/scenarios.py` | Test carts with hand-worked answers (tests and the "How to test" page) |
| `shop/shopify.py`, `SHOPIFY.md` | The Shopify export and the Shopify plan |
| `public/` | The shop: home, categories, search, product pages, packages, cart, checkout, receipt, how to test |
| `dev_server.py`, `api/index.py` | Local server (`http.server`, keep-alive) and Vercel entry (WSGI), both around the same `App.handle` |
| `loadtest.py` | Big catalog, steady load, capacity, and the database checks |
| `peak.py` | The hardest cases: 5 lakh SKUs, a flash sale, a ramp to the breaking point, a soak (`results/peak.json`) |
| `SUMMARY.md` | How it works and how it was tested, in plain words |
| `tests/` | Pricing, offer search, packages, scenarios, random carts, orders under concurrency, API, HTTP, Shopify |
