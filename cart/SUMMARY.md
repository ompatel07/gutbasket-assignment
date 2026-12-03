# Daily Brew shop: how it works and how it was tested

A plain-language summary of the second interview task: a shop that takes many orders at once, with
product codes (SKUs), packages (bundles), automatic offers and coupon codes, without the cart lagging.
Every number here was measured; the file it comes from is named. More detail:
[README.md](README.md) (how to run it, the API, design decisions), [SHOPIFY.md](SHOPIFY.md) (the
client's Shopify store), [AI_NOTES.md](AI_NOTES.md) (every problem found and how it was fixed).

## In one minute

- **What it is:** a working demo shop with a home page, categories, search, product and package pages,
  a cart, checkout and receipts. It sells 25 items of its own, and up to 5 lakh generated SKUs to prove
  speed. A "How to test" page checks every price against the live server with one button.
- **Fast with a huge catalog:** with 5 lakh SKUs, finding a product by its code takes 0.03 ms, a search
  page under 7 ms, and pricing a cart about 0.6 ms.
- **Correct under pressure:** in a flash sale, 2,000 shoppers tried to buy 100 units in the same second.
  Exactly 100 were sold, nobody was charged twice, and the coupon limited to 100 uses was never
  over-used. After 21,795 orders under extreme load, the database checks found zero errors.
- **Fair, exact prices:** the cart always finds the best mix of offers for the customer, checked against
  trying every possibility on 2,000 random carts, and 28 test carts worked out by hand match to the paisa.
- **Secure:** attack tests found five real holes (one let a once-per-customer coupon be reused by
  changing capital letters); all are fixed and each is now a permanent test.
- **Tested:** 246 automated tests for the shop (568 in the whole repository), a 42-check browser QA
  pass, a load test, and a peak test that pushed the shop past its limits on purpose to find and fix
  its weak points. Five of those weak points were real and are fixed (see the peak test below).

## What the shop does

| Feature | In plain words |
|---|---|
| SKUs | Every product has a code (`CB-CLS-6`), a price, an MRP and stock. Search by name or code |
| Packages | Several items sold together for less. Some made by hand; most made automatically by rules: a Party Pack for every cold brew flavour, a Brew Kit for every brewer, and so on |
| Auto-bundling | Add a package's items one by one and the cart gives the package price by itself, and suggests the one item that would complete a package |
| Automatic offers | "Buy 2 get 1 free", "any 3 for ₹1,499", "10% off all beans", each with start and end dates |
| Coupon codes | Percent or flat, minimum order, dates, total uses, once per customer, only some items, combines with offers or not |
| Fair to the customer | Each item gets at most one offer, and the cart picks the mix that saves the most. A coupon that would not lower the total is not used (and not used up), and the cart says why |
| Shipping and payment | Free above ₹499, else ₹49; cash on delivery up to ₹2,000 for ₹40 |

## Tech stack

| Part | What | Why |
|---|---|---|
| Server | Python 3, standard library only: no frameworks, nothing to install | Every line can be explained; nothing to patch |
| Database | SQLite in WAL mode, with its full-text search index (FTS5) | No setup, very fast reads. The SQL is standard, so moving to Postgres is small |
| Web page | Plain HTML, CSS and JavaScript, no libraries | Small, fast to load, and easy to keep under a strict security policy |
| Hosting | Vercel: the page on its global CDN, the API as one Python function | Free tier, nothing to manage |
| Money | Whole paise (integers) everywhere | Decimal fractions cannot hold ₹0.10 exactly; a shop cannot lose paise |
| Testing | pytest; Chrome driven by Playwright; our own load and peak tests | Every level is tested, from one function to thousands of buyers at once |

## How it works

```
 Browser  (the cart lives here; it changes on screen at once)
    │  each change: POST /api/price                 checkout: POST /api/orders
    ▼
 Server processes (4 here; any number, they share nothing)
    │  each works on 8 requests at a time; the rest wait their turn in order
    │
    ├── Catalog ─── SKU lookups (one query per cart), search index, 30-second cache
    ├── Pricing ─── pure functions, no database:
    │                offers ► best mix (exact search) ► coupon (tried three ways) ► shipping
    ├── Checkout ── price worked out again, then ONE transaction:
    │                take stock (only if enough) ► use coupon (only if uses left) ► save order
    └── Packages ── rules ► packages with one price formula ► checked
    ▼
 SQLite database  (one shared Postgres in production)
```

## How we made it fast

| Trick | Plain words | Measured effect |
|---|---|---|
| One query per cart | A 20-item cart is looked up in one trip to the database, not 20 | SKU lookup 0.03 ms with 5 lakh SKUs |
| Search index | Names and SKUs are indexed like a book's index, and a page reads only about 24 matches | A word in 1 lakh names: 6 ms (it was 103 ms before a fix found by the peak test) |
| "Next page after X" paging | Page 2,001 starts from the last item seen instead of counting 48,000 rows | Page 2,001 is as fast as page 1: 0.05 ms |
| Short-lived cache | Product details stay in memory for 30 seconds; checkout always reads fresh | The live cart rarely touches the disk |
| Short locks | Pricing and checks happen before the database lock is taken | The lock is held about a millisecond |
| Orderly queues | Checkouts in a server queue for the lock in order; each server works on 8 requests at a time | Past its limit the shop slows down in order instead of falling over |
| Database tidying in the background | The database's write log is copied and restarted by a background helper | Without it, checkouts collapsed at 300 a second; with it, 400 a second had 31 ms for the slowest 1% |
| Shared connections | A few database connections are shared by all visitors of a server | Memory stays around 140 MB per server (it reached 1.2 GB before) |
| Smart offer search | Items that behave the same are searched as one group, with a work limit | A 50-line cart is priced in about 7 ms |
| Instant screen | The cart changes on screen at once and the server's price follows; typing waits for a pause; an older answer never overwrites a newer one | The page never feels slow |
| CDN cache | On Vercel, catalog pages can be served from the CDN for 30 seconds | Repeat visits often never reach the server |

## How we kept orders correct when many people buy at once

1. **The server prices every order again.** If the real total differs from what the page showed, the
   order is refused with the new price: never a surprise charge.
2. **Check and change in one step.** "Take 2 if at least 2 are left" is a single database statement, so
   if two people want the last unit, exactly one gets it. Limited coupons work the same way.
3. **All or nothing.** Stock, coupon and order are saved together, or not at all.
4. **No double orders.** Every checkout carries a unique key; a double click or a retry gets back the
   order that already exists.
5. **The database double-checks.** Rules like "stock can never go below zero" are built into the
   tables, so even a bug could not oversell.

## Security

| Protection | What it stops |
|---|---|
| The server works out every price; prices sent by the browser are ignored | Changing a price in the browser |
| Database queries never contain typed text directly; search words are cleaned | SQL injection (tried with many attack strings) |
| Text is shown as text, never as page code; strict content security policy; no inline scripts | Cross-site scripting (tried with script text in every box) |
| Checkout accepts only JSON and never allows other websites | Another site placing orders for a visitor |
| Rate limits per visitor (stricter for checkout), using the visitor's real address | Bots hammering checkout |
| Size limits on requests and carts; deeply nested data refused | Crashing or tying up the server |
| Emails masked on orders; exact stock never shown | Leaking customer details or stock levels |
| Customer emails matched whatever the capital letters | Reusing a once-per-customer coupon |
| Errors without internal details; no folder listings; only the shop's public files served | Learning how the server is built |
| Overloaded servers answer "busy, try again" quickly | A traffic spike turning into minutes of silence |

## What was tested

Run them with `python -m pytest -q cart/tests` (about 30 seconds, no setup).

| Tests | What they check | Result |
|---|---|---|
| Pricing (53) | Every offer, coupon, shipping and payment rule, to the paisa | All pass |
| Offer search against brute force (8) | The cart's best mix equals trying every possibility, on 2,000 random carts | All pass |
| Hand-worked carts (30) | 28 carts whose totals were worked out by hand, priced through the API | All pass |
| Random carts (4) | 500 random carts: totals add up; a coupon never raises a total; line order does not matter; offers on the real catalog match brute force | All pass |
| Packages (16) | The price formula on 10,000 random packages; every rule; repricing after a price change; retired items; a package never costs more than its items | All pass |
| Orders at the same moment (21) | Real threads: the last units are never oversold, limited coupons never over-used, a double click makes one order | All pass |
| Attacks (53) | Coupon reuse, price tampering, SQL injection, script injection, cross-site forms, data leaks, dodging the rate limit, oversized and nested requests, security headers | All pass |
| Search and database (25) | Search pages never repeat or skip; no query reads or sorts the whole table (checked in SQLite's own plans); the background tidying keeps the log short; connections are shared | All pass |
| API, web server, Vercel, Shopify (36) | Every endpoint; the real web server; a quick "busy" answer under overload; Vercel loading the shop; Shopify payloads against Shopify's API types | All pass |
| Browser QA pass (42 checks) | Every page and product; broken links; attack text in every box; damaged saved carts; quantity limits; keyboard; phone layout; no console errors | 42 of 42 |
| Browser run on a copy of Vercel's setup (20 checks) | The whole shopping flow as Vercel serves it, including fast tapping on a phone | 20 of 20 |
| The shop's own "Run all checks" (30) | The 28 hand-worked carts, every package, and a double-clicked order, against the live server | 30 of 30 |
| Load test, 1 lakh SKUs (`results/loadtest.json`) | A busy steady pace (300 cart prices and 100 checkouts a second): typical 3.8 ms and 5.2 ms. Everyone at once: 2,521 prices and 946 checkouts a second. Then the database checks after 7,397 orders | Zero errors |
| Peak test, 5 lakh SKUs (`results/peak.json`) | Below | Zero errors |

## Peak test: pushing it past its limits on purpose

Run with `python cart/peak.py` on this laptop (8 CPU threads, Windows, other apps open: 11% of the CPU
was already busy). Four server processes shared one database; 400 connections sent the requests.
Raw numbers: `results/peak.json` (the full run at 22:33; the catalog part re-measured at 22:43 after
the last fix).

**5 lakh SKUs** (5,014 packages, 2,508 coupons, built in 10 seconds, 204 MB):

| Operation | Typical | Slowest 1% |
|---|---|---|
| Find a product by SKU | 0.03 ms | 0.11 ms |
| Search a word in 1 lakh names ("cold brew") | 6.3 ms | 10.5 ms |
| Search by SKU start ("IN-01"); listing page 1 or page 2,001 | 0.05 ms | 0.14 ms |
| Price a cart of 1–20 items | 0.64 ms | 2.4 ms |
| Price the hardest cart: 50 lines, up to 99 each, with a coupon | 6.8 ms | 16.3 ms |
| Reprice and check all 5,014 packages | 3.5 s, 0 problems | |

**Flash sale:** 2,000 shoppers released in the same instant for 1 item with 100 in stock. All 2,000
were answered in 1.08 seconds (slowest 1%: 0.42 s): **exactly 100 sold**, 1,900 told "out of stock",
the 100-use coupon used 53 times, and every count matched.

**Ramp:** more and more orders per second, each step for 8 seconds:

| Checkouts per second | Typical wait | Slowest 1% |
|---|---|---|
| 100 | 4.9 ms | 17 ms |
| 200 | 4.7 ms | 11 ms |
| 300 | 4.8 ms | 1.5 s (one catch-up pause, see limits) |
| 400 | 4.8 ms | 31 ms |
| 600 (past the limit: 471 served a second) | 471 ms | 2.7 s |

| Cart prices per second | Typical | Slowest 1% |
|---|---|---|
| 500 | 3.2 ms | 12 ms |
| 1,000 | 3.5 ms | 154 ms |
| 1,500 | 3.8 ms | 20 ms |
| 2,000 (1,941 served a second) | 5.7 ms | 373 ms |

**Soak:** one minute of 150 checkouts a second straight after the overload. Typical wait 4–6 ms in every
round; the slowest 1% was 12–23 ms in four rounds and 1.5–1.8 s in two (catch-up pauses). Server memory
went from 122–134 MB to 134–146 MB and stayed there: no leak.

**After 21,795 orders, the database checks:** stock below zero 0, units sold different from stock taken
0, coupons over their limit 0, once-per-customer coupons used twice 0, orders whose totals do not add up
0, double orders 0.

**What the peak test found and we fixed** (each measured before and after):

| Problem found | Before | After |
|---|---|---|
| Searching a common word sorted every match | 103 ms, up to 1.4 s | 6 ms |
| The database's write log could never restart under constant reads | Checkouts collapsed at 300 a second (waits of 55 s) | 300–400 a second with tens of ms for the slowest 1% |
| 100 threads per server fought over Python's GIL after an overload | Calm traffic afterwards waited 74 s; timeouts | Recovered at once (11 ms) |
| Every visitor thread held its own database connection | Up to 1.2 GB per server | About 140 MB |
| An index made for one page was used by others | Listings 300 ms | 0.05 ms |

## Limits, honestly

- **One database writer at a time.** SQLite lets one checkout write at a time. On this laptop, with 5
  lakh SKUs and carts of up to six lines, the shop served 400 checkouts a second smoothly; around 470 a
  second it reached its ceiling and orders queued, still all correct. (The 1 lakh load test reached 946
  a second, because there many checkouts are refused early: sold out, coupon used up.) Every 20–30 seconds under heavy writing there can be a pause of 1–2 seconds for
  a few orders while the database tidies its log on this Windows disk. For a bigger shop the plan is
  Postgres: orders for different products are written in parallel, and the code already uses standard
  SQL and the same one-step conditional writes, so the move is small.
- **Demo data on Vercel** lives in each running copy's temporary folder, so stock and orders reset when
  a copy restarts. A real shop points every copy at one shared database.
- **Not built:** payments, customer accounts and delivery tracking are outside this task; checkout is
  designed so a payment step can sit before an order is confirmed.

## On Shopify

The client's shop runs on Shopify, where Shopify owns the cart and checkout (in a custom theme or in
Hydrogen). There this project supplies the rules as Shopify setup, written by `python -m shop.shopify`:
packages made by rules, offers and coupons. It is also the tested logic for a Shopify Function, for what
Shopify cannot do natively ("any 3 for ₹1,499", coupon caps, the best mix of offers). See
[SHOPIFY.md](SHOPIFY.md).
