# AI notes: the cart task

Built with Claude Code. What the AI got wrong or sub-optimal, and how each was caught. The session
log is in `../ai-logs/`.

## 1. The first load test measured a network storm, not the cart

The first run had 100 clients open their connections in the same instant. The slowest 5% of requests
took over a second and the slowest 1% over 4 seconds, which looked like a slow backend. The pattern
(steps at 1 s and 3 s, exactly 5% of requests = the first request of each of the 100 clients) is TCP
connection retries when too many connections arrive at once. **Fix:** connections are opened before
the clock starts, and their time is reported separately (about 10–20 ms each). The in-process timings
showed the cart code itself takes a fraction of a millisecond.

## 2. SQLite's waiting made a few checkouts wait seconds

With several threads writing, the slowest 1% of checkouts took 2.5 s while the typical one took 1.5 ms,
all of it inside the server. SQLite's busy handler backs off to 100 ms sleeps, so waiting threads
sleep through a free lock and unlucky ones starve. **Fix, in two steps, each measured:** writers inside
a process now queue in order behind a lock (only one per process competes), and the database lock is
retried every fraction of a millisecond instead of with SQLite's long sleeps. At a steady busy load the
slowest 1% of checkouts now take tens of milliseconds. At full saturation a tail remains: that is
SQLite allowing one writer at a time, and the reason the README recommends Postgres for production.

## 3. One process was assumed to be enough

The first design ran one server process. Measured, it tops out at a few hundred requests a second
(Python's standard HTTP server and the GIL), with multi-second tails. **Fix:** several server
processes share one database file, like app servers behind a load balancer; cart quotes went from
about 360 to several thousand a second. The client side was split into processes too, so the test
machine is not the bottleneck being measured.

## 4. Smaller ones

- The "capacity" numbers alone made checkouts look slow (a typical wait over 100 ms) because every
  client sends without pause, so each waits about clients ÷ throughput. A steady-pace phase was added,
  timed from when each request was due, which is what a real busy shop looks like.
- The first full run at 1 lakh SKUs showed 3-second stalls in the first phase only, on a freshly built
  42 MB database, while the server's own time stayed at milliseconds. Each client now sends one
  untimed quote first, as a live server would already be warm; this is stated in the README.
- The load test first used a global list to pass the hot SKUs to the checks. Rewritten as a parameter.
- One HTTP test failed about once in six full runs. The server answered 413 to an oversized request and
  closed the connection without reading the body; on Windows the client, still sending, saw a connection
  reset instead of the 413. A real browser would have shown a network error. The server now reads and
  discards bodies up to 1 MB before answering; 15 runs in a row pass.
- A test passed one file at a time but leaked state when the suites ran together (in Part B); the cart
  tests each get their own database file from the start.

## Second round: demo shop, rule-made packages, offers with dates, Shopify

### 5. A generated package would have cost more than its own items

The first rules priced every package as "items' total less the rule's discount". Working the test
carts out by hand showed the Cold Brew Tasting Box at 12% off (₹2,649) cost more than the same five
6-packs added one by one, where "any 3 for ₹1,499" plus the Cold Brew Duo bring them to ₹2,549. A
customer comparing would have caught the shop out. **Fix:** the price formula also keeps every package
below what its items cost with today's or announced offers, and `packages.check()` verifies it for
every package (the demo shop's 214 pass). A test also checks that buying a package never costs more
than buying its items.

### 6. The offer search was too slow for a cart of many flavours

The exact search was checked against brute force on 2,000 random carts, but a timing test found a cart
with ten flavours of 100 g jars took 169 ms. Every flavour was searched separately although they
behave identically (same price, same offers). **Fix:** interchangeable SKUs are searched as one group
(0.3 ms for the same cart), and the search stops after a fixed amount of work (about 20 ms at worst),
handing over to a simple rule that is always valid. The brute-force test still passes.

### 7. Smaller ones

- Choosing between "offers" and "coupon" compared the goods total only. A coupon can drop an order
  below free shipping (₹540 − ₹50 = ₹490, plus ₹49 shipping): the comparison now includes shipping,
  and a coupon that would raise the total is not used. The cart says so, and the coupon stays unused.
- The load test reported one coupon whose use count differed from its redemptions: FIRST10, which the
  seed creates already used up. The check now compares uses made during the run.
- The first version labelled Decaf beans and the three hand-made packages as coming from the knowledge
  base; the KB only has the Classic and Hazelnut cold brews, Medium and Dark Roast beans and the instant
  jar. Everything else is now labelled a sample.
- A test expectation was wrong, not the code: ₹999.99 rounds down to ₹999, not ₹989.
- The browser test could not wait on page scripts: the shop's content security policy blocks the
  string evaluation Playwright uses for that, which shows the policy is on. It waits on elements
  instead. Its "Run all checks" click first landed on the paragraph that mentions the button.
- **Trade-off, measured:** auto-bundling and the offer search cost time. A 1–20 line quote went from
  about 0.23 ms to 0.5 ms in process, and saturated capacity on four processes fell from about 4,300 to
  about 2,450 quotes a second. At the steady busy pace a quote still takes about 4 ms over HTTP. The
  extra time goes on finding which packages contain the cart's items and on the search itself; one
  wasted query (looking for packages among SKUs already found as products) was removed on the way.

## Third round: the shop failed on Vercel

### 8. Every API call failed on Vercel while every local test passed

The live demo showed only "Something went wrong": no menu, no products. `api/index.py` kept the shop
object in a top-level variable called `app` and exposed a `handler` class. Vercel's Python runtime
looks for a top-level `app` and calls it as a WSGI or ASGI web application; ours was not one, so every
request failed. Nothing local caught it, because the tests and the local server only ever used the
`handler` path (Python's `http.server`), never the way Vercel loads the file. **Fix:** `api/index.py`
now exposes exactly one thing, `app`, a real WSGI application (`shop.http.wsgi`, standard library
only). New tests load `api/index.py` by file path as Vercel does, call `app` as WSGI, and serve the API
through a real WSGI server. A local stand-in for Vercel (the entry file loaded by path, `vercel.json`'s
rewrite and headers, static files from `public/`) ran the full browser test: 20 of 20 passed.
Two safety nets were added: if the platform's SQLite has no FTS5, search falls back to LIKE instead of
the shop failing to start, and if the API answers with an error page the shop now says the server is
not answering, with a retry button, instead of "Something went wrong".

### 9. Smaller ones

- On the slower stand-in, the browser test caught a race on the cart page: tapping + quickly could
  show the total for an older cart for a moment, because a price answer arrived between two taps. Each
  cart change now has a version number, answers for an older version are ignored, and the phone bar
  shows "updating…" and hides Checkout until the new price arrives. A browser check taps + three times
  quickly and checks that the total settles on the right price and stays there.
- Catalog reads (categories, products, packages, offers) now let Vercel's CDN keep them for 30 seconds
  (`s-maxage=30`, the browser always asks again), so repeat visits often do not wake the function.
  Prices, carts, orders and errors are never stored.
- The load test was rerun on the final code: every database check passed (7,395 orders, no oversell,
  no coupon over-use, no double orders). Its timings came out about three times slower, but the laptop
  was busy (other programs at about half the CPU), and building the catalog, which this round did not
  touch, was three times slower too. A side-by-side benchmark on the same machine at the same moment
  priced carts equally fast with the previous commit (1.12–1.19 ms) and the final code (1.15 ms). So
  the README keeps the numbers measured on a quiet machine at commit 0875223; rerun
  `python cart/loadtest.py` on an idle machine to measure them again.
- While refactoring the search, the AI wrote an edit script containing backslashes, which this repo's
  CLAUDE.md forbids. The file was checked afterwards: no stray backslashes, one special character kept
  where intended, and the tests pass.

## A decision made against the AI's suggestion

_To be written by the candidate._
