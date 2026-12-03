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
- One load-test run came out about three times slower while other programs used about half the CPU;
  a side-by-side benchmark showed the code was not slower (1.12–1.19 ms against 1.15 ms per cart), so
  those numbers were not published. The README's results now come from a run of the final code (after
  the fixes in 12–16) on a quieter machine.
- While refactoring the search, the AI wrote an edit script containing backslashes, which this repo's
  CLAUDE.md forbids. The file was checked afterwards: no stray backslashes, one special character kept
  where intended, and the tests pass.

## Fourth round: QA, security and peak testing

### 10. Security holes the attack tests found

Probing the running shop like an attacker found five real problems, all fixed, each now a test in
`tests/test_attacks.py`:

- **A once-per-customer coupon could be used again** by writing the same email with different capitals
  (BREW15 worked three times for one person). Customer ids are now lowercased and trimmed.
- **An order number revealed who ordered:** anyone with an order id saw the customer's email. The API
  now masks it (`pr****@example.com`).
- **The local server's rate limit could be dodged** by sending a new X-Forwarded-For header with each
  request (35 checkouts passed a limit of 30). The header is now believed only behind a proxy that sets
  it (Vercel); the local server uses the real address.
- **Deeply nested JSON** (thousands of brackets) caused a 500 error instead of a 400.
- **A coupon typed with a hyphen or space** returned an error and the cart's price disappeared; it is
  now "this code does not exist" with the price still shown.

Smaller: the local server listed folder contents (`/img/`), and the most expensive read (recomputing
every package) could be called in a loop; it is now cached for 30 seconds. Every response carried the
security headers, injection attempts in every input found nothing, cross-site form posts were refused,
and prices sent by the client were ignored.

### 11. Problems the browser QA pass found

- A damaged or hand-edited saved cart in the browser stopped the whole shop from opening. The saved
  cart is now checked line by line on load; bad lines are dropped.
- A link with a broken %-escape (for example a truncated search link) threw an error before any page
  appeared. Links are now decoded safely.
- A kept-open connection closed by the visitor printed a traceback in the server log (normal behaviour,
  not an error); it is now ignored quietly.

### 12. The peak test made checkouts collapse, and the first fix was wrong

On 5 lakh SKUs with four servers, checkouts were fine at 200 a second and collapsed at 300: typical
waits of 55 seconds, about 40 checkouts a second served. The WAL had grown to 150 MB. With four
processes reading all the time, SQLite never had a moment with no reader, so it could never restart
the WAL; a long WAL makes every read and write slower, and once it passed 1,000 pages every commit ran
a checkpoint. Each step made the next worse ("checkpoint starvation").

The story took three tries. An earlier experiment had moved checkpoints to a background thread, seen
no gain in a one-process benchmark, and been removed as not worth the code. That benchmark could not
show starvation; only the multi-process peak test did. The working fix is a background thread in each
server process that copies the WAL every 0.1 s and, once the WAL is long and fully copied, runs a
RESTART checkpoint: it waits a moment for the reads in flight, after which the WAL starts over. On the
same 5 lakh catalog, checkouts at 300 a second went from collapse to 11 ms for the slowest 1%, at 400 a
second 32 ms, and at 600 a second the shop still kept up. The WAL stayed between 11 and 45 MB.
Tests and scripts keep SQLite's default checkpoints; `tests/test_db.py` runs a busy shop with and
without the thread. The first test version was itself wrong: four threads pricing non-stop in one
process held Python's GIL and starved the writers, which looked like a database problem until the same
test without the thread showed the same starvation.

### 13. Word search was slow on 5 lakh SKUs

A word that a fifth of all names contain ("cold brew", about 1 lakh matches) took 103 ms typically and
1.4 s at worst, because the query sorted every match by SKU before taking a page of 24. Search results
now come in the order the search index already keeps them (the order products were added), with the
same "after the last SKU" paging, so a page reads about 24 matches: 6 ms typically, 11 ms for the
slowest 1%. The shop's own range, shown first, is now read through its own small index and matched in
Python with the index's rule, instead of asking the search index for every match in the catalog.
`tests/test_search.py` checks in SQLite's query plans that no catalog query reads or sorts the whole
table, which does not depend on how fast the machine is.

### 14. After an overload, the servers did not recover

The full peak test pushed quotes to 2,000 a second (past this machine's limit), then went back to a
calm 150 checkouts a second. The calm part had typical waits of 74 seconds, some requests hit the
60-second client timeout, and one server grew to 1.2 GB. The local server gives every visitor
connection its own thread: 400 connections meant 100 threads per process, all competing for Python's
GIL. Some waited over a minute for their turn, sometimes in the middle of a database read, which also
kept SQLite's WAL from restarting, and they kept working on requests whose visitors had long gone.
**Fix:** each process works on at most 8 requests at once; the rest wait their turn in order, and one
that has waited 5 seconds gets a quick "busy, try again" (503 with Retry-After) instead of a minute of
silence. A retried checkout is safe because of the idempotency key. On the same overload, quotes at
2,000 a second went from 60-second timeouts to 46 ms for the slowest 1%, and the calm round after it
was back at 11 ms.

### 15. Every server held hundreds of database connections

With one database connection per thread, each server process kept about 100 connections, each with
its own cache: about 600–730 MB per process after the overload test. Only 8 requests work at once, so
connections are now handed back after every request and reused by the next one, whatever thread
serves it. Memory stayed at 73–159 MB per process on the same test, and quotes got faster (fewer
caches, each one warmer). `tests/test_db.py` checks that 60 visitor connections use at most 5
database connections.

### 16. A fix that made other pages 6,000 times slower

The index added for the shop's own range (on `featured, category, sku`) also matched the wider
catalog's queries (`featured = 0`), and SQLite chose it for listings and SKU-prefix searches: they read
and sorted all 5 lakh rows, 300 ms instead of 0.05 ms. The query-plan test meant to catch exactly this
had an exception that let it through. **Fix:** a partial index that only holds the shop's own rows
(`WHERE featured = 1`), so SQLite cannot use it for anything else, and a corrected test that checks
listings walk the SKU index. The corrected test then caught one more: listing the shop's own range in
SKU order made SQLite walk the whole SKU index rather than sort 25 rows; it now reads the small index
in its own order and sorts in Python. Re-measured on 5 lakh SKUs: every listing and search page under
7 ms.

## A decision made against the AI's suggestion

_To be written by the candidate._
