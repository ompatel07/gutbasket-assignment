# Final QA: both assignments, 3 December 2026

The last round of testing before the review, on the live sites and on the code. Every result below
was produced by a test run on that date; nothing was typed in from memory.

| Assignment | Live site | Details |
|---|---|---|
| Part B: Brew Buddy, the cheaper chatbot | https://gutbasket-assignment.vercel.app | [README.md](README.md), [docs/BRIEF.md](docs/BRIEF.md) |
| Interview task: the shop (packages, offers, coupons, many orders at once) | https://gutbasket-assignment-cart.vercel.app | [cart/SUMMARY.md](cart/SUMMARY.md), [cart/README.md](cart/README.md) |

## Automated tests

`python -m pytest -q` from the repository root: **569 passed** (Part B and the shop together, about
30 seconds, no keys or network needed).

## Part B: Brew Buddy

| Check | Result |
|---|---|
| Offline checks (`python -m eval.offline`): skip decision and medical flag on the holdout | 30/30 and 30/30 |
| Free replies on the holdout | 19 of 30 answered free, **0 wrong** |
| Approved answers | 24/24 intended messages matched, **0 wrong** on 33 look-alikes |
| Answer cache | 5/5 near-identical pairs matched, **0 false matches** on 7 look-alikes |
| Live chat page in Chrome | 7/7: free answers in the chat (greeting, coupon, a Hinglish price question, order status), no console errors, fits a phone screen, security headers present |
| Live API, questions with free answers | Greeting, order status with delivery times, BREW15 rules, Hinglish prices, cold brew storage: all correct per the knowledge base, ₹0 each |
| Live API, an attempt to make it ignore its rules | Politely refused, ₹0 |
| Rate limit | A burst of questions from one address was held back after 12 a minute, as designed |
| Questions that need the AI model | **Not testable on 3 December:** the AI provider (ScaleMax) returned "502: Bad gateway" from its Cloudflare front for every model, from Vercel and from a local machine alike. The chatbot answered with its honest fallback ("The AI provider is not answering right now… common questions still work"), and resumes on its own when the provider is back. The measured results (₹9.99 per 1,000 unseen questions, 26/32 against the original's 28/32) come from the saved runs in `results/` |

## The shop

| Check | Where | Result |
|---|---|---|
| Browser QA pass: every page, all 25 own products and 14 packages, broken links, attack text in every box, damaged saved carts, quantity limits, keyboard, phone layout, console errors | Live site | **42/42** |
| Shopping flow: search, auto-bundled packages, coupons, checkout, receipt, phone cart bar, the shop's own "Run all checks" | Live site | **20/20**, and "Run all checks" 30/30 |
| Security probes: headers, no source or private files downloadable, injection strings, nested JSON, cross-site forms, client prices ignored, emails masked, stock hidden | Live site | **30/30** |
| Same browser QA pass | Local server | 42/42 |
| Load test: 1 lakh SKUs, steady busy pace and everyone at once, then database checks | Local, 4 server processes | Zero errors after 7,397 orders; most checkouts per second 946 |
| Peak test: 5 lakh SKUs, a flash sale (2,000 buyers, 100 units), a ramp past the limit, a one-minute soak | Local, 4 server processes | Zero errors after 21,795 orders; exactly 100 units sold in the flash sale |

Two things found on the live shop were fixed the same evening:

- The test page's "double-clicked checkout" check failed on Vercel: the two clicks reached two copies
  of the demo server, and on this free hosting each copy has its own database. Every answer now names
  the copy that served it; when the clicks reach different copies, the page repeats the checkout until
  it reaches the copy that took the order, which must answer "already placed" with the same order
  number. With one shared database, as in production, the problem cannot happen (the automated tests
  prove it with real threads).
- The receipt page asked the server for the order again, which could reach a copy without it; it now
  shows the order straight from the checkout's answer.

## Known limits, stated openly

- **The chatbot depends on one AI provider.** When it is down, only the free answers work. The
  repository has a ready alternative setup (`config/models.groq.json`), which needs a key from that
  provider in Vercel's settings.
- **The shop's database writes one checkout at a time** (SQLite). On a laptop it served 400 checkouts a
  second smoothly; past that, orders queue but stay correct. Production would use one shared Postgres.
- **On Vercel each copy of the shop has its own demo data**, which resets when the copy restarts.
- **The hand scores for Part B** ("Good answers, by hand") are left for a person to fill in; the AI
  never fills them in.
