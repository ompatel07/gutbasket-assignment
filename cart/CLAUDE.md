# Daily Brew cart: instructions for the AI tool

A cart and checkout with SKUs, packages (bundles), automatic offers and coupon codes, built for many
orders at once. Independent of Part B (the chatbot in the repo root): never edit Part B files from here.

## Structure

- `shop/pricing.py`: pure pricing engine (no I/O). `shop/deals.py`: picks the best mix of automatic
  offers (exact search, checked against brute force). `shop/orders.py`: checkout transaction.
- `shop/packages.py`: rule-made packages, the price formula, repricing and the package checks.
- `shop/catalog.py`: lookups, cache, search. `shop/db.py` + `shop/schema.sql`: SQLite, WAL, writer queue.
- `shop/http.py`: the API (`App.handle`), the `http.server` handler for `dev_server.py`, and the WSGI
  app for `api/index.py` (Vercel).
- `shop/seed.py`: the demo shop (KB items plus labelled samples), offers, coupons, generated SKUs.
- `shop/scenarios.py`: hand-worked test carts, used by the tests and the shop's "How to test" page.
- `shop/shopify.py`: Admin GraphQL export, checked against the copied input types. `SHOPIFY.md`.
- `public/`: the demo shop (hash routes). `loadtest.py`: speed and correctness.

## Commands

- Tests: `python -m pytest -q cart/tests`
- Demo: `python cart/dev_server.py` (http://localhost:8001, test guide at `#/guide`). After a schema
  change, delete `cart/data/*.db`: tables are created, never altered.
- Packages: `python -m shop.packages data/demo.db` (from `cart/`): regenerate, reprice, check.
- Shopify export: `python -m shop.shopify data/demo.db` (from `cart/`).
- Load test: `python cart/loadtest.py` (writes `results/loadtest.json` and the README results block)
- Peak test: `python cart/peak.py` (5 lakh SKUs, flash sale, ramp, soak; about 15 minutes; writes
  `results/peak.json`). Run load and peak tests on an idle machine and run nothing else meanwhile.
- Server processes must be created with `App(..., server=True)` (background WAL checkpoints); without
  it, constant reads starve SQLite's checkpoints and checkout capacity collapses (AI_NOTES.md, 12).

## Rules

- Money is integer paise. Never floats.
- Checkout never trusts the client's price: recompute, compare `expected_total_paise`.
- Anything that can be oversold changes with a conditional write inside the transaction
  (`... WHERE stock >= ?`, `... used_count < max_uses`), in sorted SKU order.
- Every checkout needs an idempotency key; a repeated key returns the same order.
- Keep transactions short: price and validate before `db.transaction()`.
- Standard SQL only (Postgres-ready), apart from the FTS5 search table.
- A behaviour change needs a test; anything about concurrency needs a test with real threads.
- Do not type numbers into the README results block; `loadtest.py` writes it.
- Standard library only. Ask before adding a dependency.
- No inline scripts or styles in `public/` (strict CSP); text goes in with textContent, never HTML.
- Do not write edit scripts that contain backslashes. Use the edit tool.
- `api/index.py` exposes one top-level name Vercel looks for: `app`, a WSGI application. Never put
  anything else in a variable called `app`, `application` or `handler` there (it broke the live demo).
- Every expected number in `shop/scenarios.py` is worked out by hand, with the sum in `why`. Never
  copy a number from the engine's output into a scenario to make it pass.
- A unit gets at most one automatic offer. Any change to `shop/deals.py` must keep the brute-force
  test (`tests/test_deals.py`) passing.
- Package prices come only from `package_price()`; `packages.check()` must stay empty for the demo.
- Items from the knowledge base are marked as such in `shop/seed.py`; everything else is labelled a
  sample. Do not present sample items as Daily Brew facts.
