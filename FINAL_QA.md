# Final QA: both assignments, 3 to 5 December 2026

The last rounds of testing before the review, on the live sites and on the code. Every result below
was produced by a test run on the date given; nothing was typed in from memory.

| Assignment | Live site | Details |
|---|---|---|
| Part B: Brew Buddy, the cheaper chatbot | https://gutbasket-assignment.vercel.app | [README.md](README.md), [docs/BRIEF.md](docs/BRIEF.md) |
| Task 2: buy X get Y offers in a Shopify cart drawer | https://daily-brew-demo.myshopify.com (password protected) | [shopify/README.md](shopify/README.md) |
| Earlier interview task: the shop (packages, offers, coupons, many orders at once) | https://gutbasket-assignment-cart.vercel.app | [cart/SUMMARY.md](cart/SUMMARY.md), [cart/README.md](cart/README.md) |

## Automated tests

`python -m pytest -q` from the repository root: **669 passed** on 5 December (Part B, the shop and the
Shopify store together, about 35 seconds, no keys or network needed). The Shopify drawer's JavaScript
has its own tests: `node --test "shopify/tests/*.test.mjs"`, **62 passed**.

## 5 December, later: an Add is drawn before Shopify answers

Add to cart now shows the new line in the drawer at once, with its free items, the offer names, the count,
the total and the savings strip, drawn in Horizon's own markup. About a second later Shopify's answer
takes its place; if Shopify refuses, the drawing is taken back. Live on the store.

| Check | Result |
|---|---|
| Forecast of the cart (`node --test`) | 8 new tests: the shop's money format, reading the drawer's cart JSON, and 6 on the forecast, written from Shopify's real answers: a new item goes on top, and of a French Press and its mug sent together the mug ends on top; a line with a discount keeps new units on a line of their own above it; the second coffee jar of a size makes a full-price line on top and the first jar half price; plain items grow in place; several adds in a row keep unique keys |
| Theme generator (`pytest`) | 6 new tests: the product page carries each size's price, picture and options; drawing data only in the shop's currency; offer names in the page data; every item a drawer button or free gift can add is listed (28); picture links and prices; the new CSS rules |
| Local Chrome, the store's own page and assets, Shopify's real answers saved from the store played back | Empty cart to French Press and mug, a second French Press, a second coffee jar ("Add 1 more"), and a phone-sized screen: the drawn rows matched the rows Shopify then sent (names, quantities, prices, sale prices, offer names, row heights), and so did the count, the total and the cart bubble. A refused add: the drawing taken back, the drawer closed again, Horizon's own error shown. A suggestion's Add (grinder and free beans): drawn with the fly-to-cart animation, but no real answer was saved to compare it with. No script errors in the console. |
| A bug the browser run found | One variable was declared inside a `try` and used after it, so a drawing that succeeded threw an error. Fixed before the deploy; the unit tests had not reached that code. |
| Live store, read back after the deploy | The product page renders the new data with no Liquid errors and no missing translations; the cart JSON carries the cart's savings (399 cents on the test cart) and each line's offer names; the test cart was emptied afterwards |
| Live theme compared with a snapshot taken just before | Exactly 4 of 517 files changed (`assets/bxgy-cart.js`, `snippets/bxgy-cart-json.liquid`, `snippets/bxgy-data.liquid`, `snippets/bxgy-progress.liquid`); none added or removed. The earlier state is git tag `before-instant-lines`. |

Cost: the script grew from 33 KB to 66 KB (10.7 to 20.3 KB compressed), and every page carries about 5 KB
more data (numbers in [shopify/README.md](shopify/README.md), written by `report.py`). Not checked by a
script: clicking through on the live store in a real browser, because of the bot check below.

## 5 December: the Shopify store, faster and with a smaller catalogue

A few direct requests to the store showed where the time goes. A cart change takes Shopify about
0.85 to 1.2 seconds (it works out all 25 automatic offers each time); drawing the drawer alone took about
0.2 seconds, reading the cart about 0.2. So the delay a shopper feels is the number of requests made one
after another. Changes, live on the store:

| What | Before | Now |
|---|---|---|
| Add to cart on a product page, earning a free item (French Press and mug) | 3 requests in a row: add, read the cart, add the mug | **1**: the product and the mug together |
| Add to cart on a product page, nothing free | 2 in a row: add, read the cart | **1**: the cart comes back inside the redrawn drawer |
| Add from a drawer suggestion | 1 | 1, and the cart count comes from the redrawn drawer |
| Opening another page | requested on click | requested when the link is hovered (Chrome and Edge), never the cart, checkout, account or discount links |
| Big range | 10,000 products | **1,000**: 9,000 deleted in one bulk run, 0 errors, all 1,000 still published |

| Check | Result |
|---|---|
| Live theme files, read back through the Admin API | Horizon's product form carries the two edits, the drawer renders the cart JSON, the page head has the hover rules |
| One real add on the live store (direct request, as the new product form sends it) | The French Press at $13.99 and the free mug at $0 added in one request; the cart read back from the redrawn drawer had every field the script checks |
| A product page, as the store renders it | carries the product's type and price (`"product":{"type": "Brewers", ...}`), which the script needs to work out the free items |
| Simulated cart (`node --test`) | 11 new tests: one request for a product page Add with a free item, Horizon's own request when nothing is free, an unknown form field, a product not on the page, another change on its way, a free item or the product sold out, a page opened from hover while the cart changed |
| Simulated shoppers (`node shopify/tests/soak.mjs 5000`), rerun after the change | 150,000 random cart requests: **0** shoppers with a wrong free item |

Not checked by a script: clicking through the product page in a real browser. The bot check came back
after the first scripted visits of the day, and it was not worked around. The fallback is safe by
design: if the script is not loaded or answers null, Horizon's product form runs its own code unchanged.

## 4 December: the Shopify store

| Check | Result |
|---|---|
| Offers in Shopify's own discount engine (`python shopify/check_offers.py`, real price calculations on the store) | **68 of 68**: each of the 25 offers alone, the free item alone (stays full price), per-order limits, one cart earning every offer at once, 29 random carts built by the drawer's own rules (free items must add $0 to the bill), and 4 coupon checks |
| Coupon minimums | Shopify counts a coupon's minimum spend after the free items come off. The drawer's "spend $X more" line uses the same number, and Shopify refused or applied BREW10 and SAVE5 exactly as the drawer said |
| Simulated shoppers (`node shopify/tests/soak.mjs 5000`) | 5,000 shoppers, 150,000 random adds, removes and quantity changes: **0** ended with a wrong free item |
| The re-read rule (`node shopify/tests/guard_check.mjs`) | 27 of 2,000 shoppers ended wrong without it, 0 with it |
| Live theme files, read back through the Admin API | The Offers page template, the jump links, the Remove button on free items and the "Add it back" data are all on the published theme |
| Offers section, rendered in Chrome at 1440 and 390 pixels | Home page: 16 cards (6 per kind, the rest on the Offers page), Offers page: all 25, no sideways page scroll on either |

Found and fixed on 4 December:

- **Free items could not be removed.** Their line had no Remove button. Every line now has a visible
  "Remove". Removing a free item turns that offer off for this cart, so the drawer does not add it
  straight back, and the offer's row says "You removed the free mug. Add it back".
- **Offers were hard to find.** They sat in one sideways-scrolling row on the home page. There is now
  an **Offers** page in the main menu, grouped into free gifts, buy more pay less, half price and
  coupon codes, with jump links at the top. The home page shows a preview with "See all" links, and
  every offer in the drawer links to the product or range that earns it.
- **One offer could never be earned.** The coffee scale was sold out (it came over from the demo shop
  with no stock), so "buy a coffee scale, get a tote bag free" could not happen. It is in stock now, and
  a test checks that every offer's product is in stock.
- **Two files styled the same class.** Shopify joins every theme file's styles into one stylesheet, so
  the home page's coupon chips and the drawer's coupon rows overrode each other. The home class was
  renamed, and a test now fails if two files style the same class.
- **A link arrow wrapped onto its own line** under long product names on the offer cards. Fixed.

Not checked by a script: the drawer in a real browser on the live store. Shopify shows a Cloudflare
"Verify you are human" page to automated browsers on the password page, and the scenarios in
`shopify/check_drawer.py` were not forced past it. The drawer logic is covered by the tests and checks
above. In a normal Chrome window, the steps in [shopify/README.md](shopify/README.md) ("Try it")
take about two minutes.

## 4 December: Brew Buddy re-checked

| Check | Result |
|---|---|
| Offline checks (`python -m eval.offline`) | Unchanged: skip and medical decisions 30/30 and 30/30, 19 of 30 free replies with 0 wrong, approved answers 24/24 with 0 wrong on 33 look-alikes, cache 5/5 with 0 false matches |
| Live API, questions that need the AI model | **Working again** (the provider was down on 3 December): the cold brew storage and "French press or pour-over" questions were answered correctly at about ₹0.01 each |
| Live API, privacy and safety | A phone number in a question reached the provider as "[phone]"; an attempt to make it ignore its rules was refused; a pregnancy question got the fixed reply: no medical advice, a pointer to their doctor, and the caffeine in one bottle |
| Live API, bad requests | Empty and over-long questions, broken JSON, wrong types, a form post and a cross-site post were all refused (400 or 403); an oversized chat history got 413 |
| Live site | Strict content security policy, HSTS, nosniff and no-referrer headers; `.env`, the source code, `kb/` and `config/` are not downloadable |
| Chat page in Chrome, desktop and phone | 10/10: a typed question gets the right answer, HTML typed into the chat is shown as text, nothing sticks out sideways, no console errors |

## 3 December: Brew Buddy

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

## 3 December: the earlier shop demo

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

- **The Shopify drawer was not driven by a script in a real browser on the live store** (bot check,
  see above). Shopify allows at most 25 automatic discounts, so the store runs 25 offers.
- **The chatbot depends on one AI provider.** When it is down, only the free answers work. The
  repository has a ready alternative setup (`config/models.groq.json`), which needs a key from that
  provider in Vercel's settings.
- **The shop's database writes one checkout at a time** (SQLite). On a laptop it served 400 checkouts a
  second smoothly; past that, orders queue but stay correct. Production would use one shared Postgres.
- **On Vercel each copy of the shop has its own demo data**, which resets when the copy restarts.
- **The hand scores for Part B** ("Good answers, by hand") are left for a person to fill in; the AI
  never fills them in.
