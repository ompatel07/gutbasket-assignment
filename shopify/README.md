# Task 2: the Shopify cart drawer, with 25 Buy X Get Y offers

A Shopify development store for the made-up brand Daily Brew, with Horizon's cart drawer reworked for
Buy X Get Y offers. Everything is in Shopify itself: Shopify's own automatic discounts do the pricing,
the theme does the drawer. There is no app and no server of ours.

- **Store:** https://daily-brew-demo.myshopify.com (a development store, so it asks for a password; it is in the email)
- **Theme:** "Horizon + Daily Brew BXGY cart" is the live theme. The untouched Horizon stays in the store
  (unpublished) for comparison.

## Try it

1. Open the store and enter the password. **Offers** is the second item in the menu: every one of the 25
   offers as a card, with jump links to each kind (second one half price, free gifts, buy more pay less, half
   price, coupon codes), then the products that take part. Every card links to the product to buy. The **home page** opens on
   the same offers, the first 6 of each kind, with "See all". The announcement bar links to the Offers page.
2. Open the **French Press**. Under **Add to cart** the page lists the offer it is part of (a free mug).
   Press **Add to cart**: the cart drawer slides in at once with the French Press and its free mug already in
   it, the mug on top, the count, the total and "1 free item added for you" included, before Shopify has
   answered. The script draws them the way Shopify will (see "How it stays fast", item 13). The two go to
   Shopify in one request, and about a second later Shopify's own drawer takes the drawing's place, the offers
   panel with it. If Shopify refuses the add, the drawing is taken back and the drawer is as it was.
   **Second one half price:** the first offers on the home page are the **Daily Brew Coffee Jar**, one product
   in three sizes (100 g $2.00, 200 g $3.50, 500 g $8.00). Two jars of the same size: the second is half price
   (2 x 100 g = $4.00, you pay $3.00). A 100 g and a 200 g jar are not a pair. One Shopify discount per size
   makes sure of that. With one jar in the cart, the drawer says "Add 1 more: it's half price". Press it: the
   second jar appears at once and the pair already costs $3.00.
3. In the cart, your products come first, above the offers. The **Daily Brew Mug** is at **$0.00**,
   labelled "Free with your order", with its quantity buttons locked. A strip above the lines says
   "1 free item added for you · you save $…". Every line has a **Remove** button with the word on it.
   Remove on the free mug takes it out for good: the panel says "You removed the free Daily Brew Mug" with
   **Add it back**, and the mug is not added again by itself.
4. Under the lines, the offers panel, with **See all 25 offers** at its top. Each offer's name links to the
   product to buy:
   - **Applied to your cart**: one line per offer you already get (✓ Buy a French Press, get a Daily Brew mug free);
   - **Almost there**: what to add for the next offer, with a one-tap **Add 1 more**;
   - **Get a free gift**: up to 3 products that each earn a free item, with an **Add** button. The product
     and its free item arrive together, in one request. Products already in the cart are not suggested;
   - **Coupons**: SAVE5, BREW10 and BREW15, each with "Spend $… more" until the cart is big enough, then
     **Apply**. The order coupons do not stack, so applying one replaces the other; free shipping (FREESHIP)
     is entered at checkout.
5. Remove the French Press: the free mug leaves with it.
6. Add 2 **Instant Coffee** jars: a third jar is added free, by itself ("buy 2, get 1 free"). It is a copy of
   your cheapest jar, the one Shopify makes free. Add a third jar yourself instead: the free one goes, because
   Shopify now makes one of yours free.
7. Add a **Moka Pot**: the panel offers "Add Espresso Roast Beans at half price" as a button. Half-price
   items are never added for you, because you would pay for something you did not choose.
8. Open **Big range** in the menu and add any 2 single-origin lots: a free **Coffee Scoop** is added. That
   offer covers 375 products through one product type. Add any 4 boxes of **drip bags**: 2 more are
   added free (buy 4, get 2), copies of your cheapest box.
9. "All 25 Buy X Get Y offers" at the bottom of the panel lists every offer by kind, each linked.

## What was wrong with the drawer, and what changed

Shopify applies a Buy X Get Y discount **only when the free item is already in the cart**. Horizon's
drawer knows nothing about offers, so a shopper who buys a French Press and never adds the mug never gets
the free mug. They do not even know there was one.

| | Original Horizon | This drawer |
|---|---|---|
| Buy a French Press | the mug is not in the cart: no free mug unless the shopper finds it and adds it | the mug is added at $0, in the same request as the French Press |
| What Add to cart shows at once | nothing: the drawer opens with the new line when Shopify answers (about 1 s) | the drawer, with the new line, its free items, the count and the total; Shopify's answer then takes the drawing's place |
| Requests for Add to cart on a product page | 2 in a row (add, read the cart) | 1: the cart comes back inside the redrawn drawer |
| Requests for Add to cart that earns a free item | (no free item) | 1: the product and its free item together (before this change: 3 in a row) |
| Requests when a free item changes later | (does not happen) | 1, and it brings back the redrawn drawer |
| Opening another page | the page is requested on click | requested when the link is hovered, so it opens at once (Chrome, Edge) |
| Buy 2 jars ("buy 2, get 1 free") | the shopper has to know to add a third | the free third jar is added by itself, a copy of their cheapest jar |
| How close am I to an offer? | not shown | "Almost there" rows under the cart lines, drawn by Shopify with the drawer, with a one-tap "Add 1 more" |
| Half-price offers | not shown | one-tap button |
| Adding a suggested product that earns a gift | (no suggestions) | 1 request: the product and its free item together, one redraw |
| Applying a coupon | type it in | 1 request, the button says "Applying…" at once |
| Free item's quantity | (not applicable) | locked; removed when the cart stops qualifying |
| Removing items | a bin icon with no label | every line says **Remove**; a free item can be removed too, stays out, and has **Add it back** |
| What else could I add? | nothing | up to 3 products that each earn a free gift, with an Add button |
| Coupon codes | a box to type one in, if you know it | each code with how much more to spend, then one-tap Apply |
| Where are the offers? | nowhere | an **Offers** page in the menu (all 25, jump links by kind, the products), the home page (right under the banner), each product page (under Add to cart), the announcement bar, and the drawer (links to each offer's product) |

## The 25 offers

Shopify allows 25 active automatic discounts per store; these are all 25. The task asked for at least 10.

<!-- offers:start -->
| # | Offer | How the drawer handles it | Per order |
|---|---|---|---|
| 1 | Buy 2 Coffee Jars (100 g), get the second at half price | every 2nd unit of the same size half price, with an Add 1 more button (named products) | no limit |
| 2 | Buy 2 Coffee Jars (200 g), get the second at half price | every 2nd unit of the same size half price, with an Add 1 more button (named products) | no limit |
| 3 | Buy 2 Coffee Jars (500 g), get the second at half price | every 2nd unit of the same size half price, with an Add 1 more button (named products) | no limit |
| 4 | Buy 2 Instant Coffee jars, get 1 free | free unit added by itself, a copy of the cheapest (named products) | no limit |
| 5 | Buy 4 bags of Dark Roast, get 1 free | free unit added by itself, a copy of the cheapest (named products) | no limit |
| 6 | Buy 2 Hazelnut cold brew 6-packs, get 1 free | free unit added by itself, a copy of the cheapest (named products) | no limit |
| 7 | Buy 2 cold brew concentrates, get 1 free | free unit added by itself, a copy of the cheapest (named products) | no limit |
| 8 | Buy a French Press, get a Daily Brew mug free | free item added by itself (named products) | 1 |
| 9 | Buy a pour-over dripper, get paper filters free | free item added by itself (named products) | 1 |
| 10 | Buy a hand grinder, get Medium Roast beans free | free item added by itself (named products) | 1 |
| 11 | Buy a steel tumbler, get instant coffee sticks free | free item added by itself (named products) | 1 |
| 12 | Buy a coffee scale, get a Daily Brew tote bag free | free item added by itself (named products) | 1 |
| 13 | Buy the 1 kg Medium Roast, get Decaf beans free | free item added by itself (named products) | 1 |
| 14 | Buy 2 Vanilla cold brew 6-packs, get a cold brew taster free | free item added by itself (named products) | 1 |
| 15 | Buy 2 Oat Milk Cold Brew Latte 6-packs, get cork coasters free | free item added by itself (named products) | 1 |
| 16 | Buy 2 bags of Coorg beans, get bag clips free | free item added by itself (named products) | 1 |
| 17 | Buy 2 Hazelnut instant jars, get hazelnut syrup free | free item added by itself (named products) | 1 |
| 18 | Buy a moka pot, get espresso roast beans at half price | one-tap half-price button (named products) | 1 |
| 19 | Buy a cold brew jar, get a Classic 6-pack at half price | one-tap half-price button (named products) | 1 |
| 20 | Buy a Mocha cold brew 6-pack, get caramel syrup at half price | one-tap half-price button (named products) | 1 |
| 21 | Buy Araku single origin beans, get vanilla syrup at half price | one-tap half-price button (named products) | 1 |
| 22 | Buy 2 single-origin lots, get a coffee scoop free | free item added by itself (a product type) | 1 |
| 23 | Buy 5 cold brew batches, get 1 free | free unit added by itself, a copy of the cheapest (a product type) | no limit |
| 24 | Buy 4 boxes of drip bags, get 2 free | free unit added by itself, a copy of the cheapest (a product type) | no limit |
| 25 | Buy 3 jars from the instant range, get a drip bag sampler free | free item added by itself (a product type) | 1 |
<!-- offers:end -->

## How it stays fast with a big catalogue and many offers

A cart change (add, remove, a quantity) takes Shopify roughly 0.85 to 1.2 seconds (a few direct requests
on 5 December; drawing the drawer alone took about 0.2 seconds, reading the cart about 0.2). Most of that is Shopify working out the store's 25 automatic offers, and no theme can make it
shorter. What the shopper feels is how many such requests happen **one after another**, so the rule is: one
request per tap, and nothing read back afterwards.

1. **No server of ours.** Pages, the theme and the script come from Shopify's network, and Shopify's
   discount engine does the pricing. Nothing of ours can be overloaded.
2. **No extra request to decide.** The script decides from the cart the theme already received with its own
   update. If no free item has to change, it sends nothing.
3. **One request when something changes, with the redrawn drawer in it.** Adding or removing a free item
   asks Shopify for the new drawer HTML in the same request (the Section Rendering API), so there is no
   second round trip.
4. **The offer panel is drawn by Shopify, inside the drawer.** It arrives with the drawer, costs no request,
   and can never disagree with the lines under it.
5. **One pass over the cart for all 25 offers** in the panel's Liquid code, not 25 passes.
6. **Offers on a whole product type**, like "any 2 single-origin lots", name the type, not 375 product
   ids. Checking a line costs the same for 4 products or 4,000, and the page carries no long id lists.
7. **One small script, loaded as a module.** It runs after the theme's own update and never blocks the drawer.
8. **Suggestions and coupons cost no request.** They are drawn in the same Liquid pass as the panel: the
   suggestions look up 5 fixed products (Shopify allows 20 such lookups a page), and a coupon's "spend $… more"
   is plain arithmetic on the cart total. Applying a coupon is one request that brings back the redrawn drawer:
   the codes already in the cart are written into the drawer, so nothing has to be read first.
9. **Every Add sends one request, on the product page and in the drawer.** On a tap, the script first works
   out which free items the new product earns, then sends the product and those free items together. Before,
   that took three requests in a row (add, read the cart, add the gift) and two redraws. On the product page
   this is two small edits to Horizon's product form: it asks the script first, and if the script is not
   loaded yet, or the add earns nothing, the form sends its own request exactly as Horizon wrote it.
   The free items go with the add only when no other cart change is on its way; otherwise the queue adds them
   just after, from the cart Shopify sends back.
10. **Nothing reads the cart back after a change.** The redrawn drawer carries the cart as a small piece of
   JSON (`snippets/bxgy-cart-json.liquid`), so Horizon no longer sends its own second request to read
   `/cart.json` after an add. If that JSON is ever missing or incomplete, Horizon reads the cart as before.
11. **Pages open on hover.** The theme tells Chrome and Edge (Speculation Rules) to fetch a page when the
   shopper rests on its link, so the click opens it at once. Never the cart, checkout, account, password or
   discount links. If the cart changed between the hover and the click, the page reads the cart once and
   redraws the drawer.
12. **Every tap answers at once.** Buttons say "Adding…" or "Applying…" as soon as they are pressed, and the
   strip above the lines says "Updating your free items…" while a free item is on its way.
13. **An Add is drawn before Shopify answers.** The drawer shows the new line at once, in Horizon's own
   markup: picture, name, size, price, the free items it earns, the offer names under the lines, the count,
   the total and the savings strip. The script works out the new cart the way Shopify does (`preview` in
   `bxgy-core.js`, tested against Shopify's real answers): a new product goes on top; a line that already
   carries a discount keeps new units on a line of their own above it; the second jar of a size takes the half
   price. What it needs is in the page: the product page's own sizes and prices, and the 28 items a drawer
   button or a free gift can add, with the shop's money format and words, written by Liquid. When Shopify
   answers, Horizon's redraw turns the drawn rows into the real ones; if Shopify refuses, every drawn change
   is taken back. Until then the drawn line's buttons do nothing, because they need Shopify's line key.
   Nothing is drawn when the drawing could be wrong: an add with its own fields (an engraving), an item whose
   price the page does not carry, or a cart in another currency than the shop's. Those wait for Shopify, as before.
14. **The home page stays light.** The offer cards are plain HTML written once by `theme.py` (no lookups on
   each visit), their pictures load lazily at the size shown, and the product rows are Horizon's own sections.

### Correct under fast taps

Shoppers tap fast, and two cart requests can cross on the way to Shopify, which then applies them in either
order. The script handles that:

- one sync at a time, always from the newest cart, so 6 quick taps lead to the right free items, once;
- Horizon announces a cart change when its request *starts*. If that request was the only cart change on its
  way and nothing has started since, the cart it brought back is certainly current and is used as it is.
  Otherwise the script reads the cart again before deciding. Usually nothing overlaps, so this costs nothing;
- a sold-out free item is asked for once, then left alone for the visit;
- every free line carries a hidden tag (`_bxgy_gift`), so free items never count towards another offer and
  the script only ever removes lines it added.

`tests/guard_check.mjs` shows the re-read rule is needed: the same simulated shoppers, with and without it
(numbers under Results).

### Correct in Shopify's own pricing: no item is in two offers

A free item is only free if Shopify's discount engine agrees. `check_offers.py` asks it directly: it
builds carts, lets the drawer's own rules add the free items, and has Shopify price them (the Admin API's
`draftOrderCalculate`, which saves nothing). The first run, on the earlier set of offers, found carts
where a "free" item was charged. Experiments with the same tool showed why:

- **each unit in the cart counts towards one offer only.** One French Press earned "free mug" and "any
  brewer, free tote bag", but Shopify gave only one of them, and the tote was charged;
- two offers that give the same item do not both apply, even with two of it in the cart;
- a unit made free never counts towards another offer.

So the 25 offers were redesigned so that **no product and no product type is in two offers**, as a buy
item or as a gift (3 products were added to keep 25 offers). With that rule the drawer's arithmetic and
Shopify's are the same, and a test (`tests/test_shopify_store.py`) stops anyone adding an overlapping offer.
The check now prices every drawer cart twice, without and with the free items the drawer added: the two
bills must be equal. That is what "free" means to the shopper, and it does not depend on which line
Shopify puts the discount on (for "buy 4, get 2" it sometimes takes it off the shopper's own box at the
same price). Numbers under Results.

## Results

All numbers below are written by `python shopify/report.py` from the files in `shopify/results/`.

<!-- results:start -->
- **Script:** one file, 66.1 KB, 20.3 KB compressed, no libraries, loaded as a module (it never blocks the page).
- **Offer data on every page:** 5.2 KB, 1.1 KB compressed, plus a few bytes per cart line.
- **Data for drawing an Add at once, on every page:** 5.4 KB for the 28 items a drawer button or a free gift can add (1.2 KB compressed), plus the shop's money formats, its words for the cart and 3 of Horizon's icons, written by Liquid.
- **Catalogue:** 40 core products and gifts, plus 1,000 big-range products, 1,000 of them published. The first load had 10,000; `big_range.py --trim 1000` deleted 9,000 in one bulk run (5 min, 0 errors).
- **Fast shoppers, simulated** (`node shopify/tests/soak.mjs 5000`): 5,000 shoppers, 150,000 cart requests, many of them overlapping on purpose, against the store's 22 offers (free gifts, half price, and buy N get M free, whose free unit must be a copy of the shopper's cheapest item). Shoppers left with a wrong free item: **0**. Requests the drawer added in this rough test: 0.402 per shopper request (15,296 adds, 7,341 updates, 37,588 re-reads after overlaps); a calm shopper causes one only when a free item changes.
- **Time to decide** what free items a cart needs: 7.5 µs for 10 lines, 25 µs for 50, 48.6 µs for 100 (all 22 offers, Node v24.15.0).
- **The re-read rule is needed** (`node shopify/tests/guard_check.mjs`): of the same 2,000 simulated shoppers, 34 ended with a wrong free item when the queue always trusted the cart a change brought back; 0 with the rule.
- **Offers in Shopify's own discount engine** (`python shopify/check_offers.py`): **71 of 71** checks passed: each of the 25 offers on its own, the free item alone (stays full price), per-order limits, one cart that earns every offer at once, and 30 random carts built by the drawer's own rules (47 free lines worth $151.51), each priced by Shopify without and with the free items: the free items must add $0 to the bill.
  4 more check coupon minimums: Shopify counts the spend after the free items, and refused or applied each coupon just as the drawer's spend-more line said.
<!-- results:end -->

## Honest limits

- **Shopify's bot check.** After many scripted visits, Shopify answers scripted logins to the storefront
  password page with "Verifying your connection" (now a "Verify you are human" box). The browser scenarios
  (`check_drawer.py`) cannot run unattended while that lasts, and we did not work around it. Scripted visits
  that got through on 3 and 4 December showed: the free mug added at $0, labelled, its remove button hidden;
  the new home page and product page with no Liquid errors; a French Press added to the cart bringing the
  free mug and tote with it (3 items, under the earlier offers: the tote offer was later removed, see
  "Correct in Shopify's own pricing"); and 3 suggestions drawn in the drawer's HTML. The coupon **Apply**
  button has not been pressed on the real store yet: it is tested against the simulated cart
  (`tests/bxgy-cart.test.mjs`), including the case where Shopify refuses a code and the old codes are put back.
- **Load.** Shopify runs the storefront and the cart, and load-testing Shopify's servers is not ours to do,
  so we did not. What we can load-test is our own code: the queue under 1.5 million overlapping requests,
  and the time to decide. The theme adds at most one cart request per free-item change. Shopify's own times
  were taken from only a few direct requests (see "How it stays fast"), because more scripted visits bring
  back the bot check.
- **Other tabs.** A change made in another tab is picked up at the next change in this one.
- **A removed free item** stays out for that cart until the shopper presses **Add it back**, even if they
  later remove and add the product again. The choice is the cart attribute `_bxgy_declined`; the merchant
  sees it on the order in the admin. Whether checkout shows it to the shopper was not checked.
- **Half-price items** need one tap, by design: adding something the shopper pays for without asking is the
  "sneaking into the basket" pattern that consumer law in the EU and UK forbids. Every free item is automatic.
- **The one-request Add on the product page** is tested against the simulated cart (`tests/bxgy-cart.test.mjs`)
  and was checked on the live store with direct requests: the French Press and its free mug added in one
  request, and the cart read back from the redrawn drawer with every field the script checks. It has not
  been clicked through in a scripted browser, because of the bot check above. If the script is not loaded or
  the cart JSON is missing, the product form works exactly as Horizon wrote it.
- **Adds drawn at once** are the script's forecast of Shopify's answer. It was checked in a local Chrome on
  the store's own page, with Shopify's real answers saved from the store played back: an empty cart to a
  French Press and its mug, a second French Press, a second coffee jar, and a phone-sized screen. Each time
  the drawn rows, count and total matched the rows Shopify then sent, and a refused add was taken back. A
  suggestion's Add (a grinder with its free beans) was drawn the same way, but no real answer was saved to
  compare it with. On the live store the new page data and the cart's new fields (offer names,
  savings) were read back without errors, but the drawing has not been clicked through there, because of the
  bot check. A wrong forecast lasts about a second and is never what the shopper pays: Shopify's answer
  replaces it. Drawing costs page weight: the script grew from 33 KB to 66 KB (10.7 to 20.3 KB compressed)
  and the page carries the data under Results.
- **Pages fetched on hover** use Chrome's and Edge's Speculation Rules. Other browsers ignore them and open
  pages as before.
- **More than 25 offers** would need discount codes or a Shopify Function; automatic discounts stop at 25.
  The 4 coupon codes are code discounts, so they do not count towards the 25.
- **Prices** are in US dollars, converted from the shop's rupee prices at ₹85 to $1, because the development
  store's currency is USD. Every big-range product is a labelled sample.

## Files

| File | What it does |
|---|---|
| `catalog.py` | The products, the 1,000-product big range and the 25 offers: one list that drives everything |
| `seed.py` | Puts the core products, pictures, collections and menu into the store, and the Offers collection (every product tagged "Offer") |
| `big_range.py` | Loads the big-range products with two Shopify bulk operations; `--trim 1000` cut the first 10,000 down to 1,000 with a third |
| `offers.py` | Creates or updates the 25 automatic discounts and the 4 coupon codes; `--remove-others` first deletes Buy X Get Y discounts no longer in `catalog.py` |
| `theme.py` | Copies Horizon and makes the edits below; `--publish` makes the copy the live theme |
| `look.py` | The store's look: the Offers page, home page offers, product page offers, banner, announcement bar, colours and fonts |
| `theme/sections/bxgy-offers.liquid`, `theme/blocks/bxgy-product-offers.liquid` | Generated by `look.py` (kept here for review) |
| `theme/assets/bxgy-core.js` | The rules, the queue and the forecast of the cart after an Add, with no browser code, so Node tests them |
| `theme/assets/bxgy-cart.js` | Connects the core to the page: Horizon's cart events, Shopify's cart API, and the drawing of an Add before Shopify answers |
| `theme/snippets/*.liquid` | Generated: the offer panel, the cart as JSON and the page data, with what drawing an Add needs (kept here for review) |
| `check_offers.py` | Prices carts in Shopify's discount engine to check every offer, and the carts the drawer builds (`tests/drawer_carts.mjs`), without and with their free items |
| `check_drawer.py` | The browser scenarios on the real store |
| `pictures.py` | Draws the product pictures |
| `report.py` | Writes the tables and results in this file |
| `tests/` | `test_shopify_store.py` (Python) and `bxgy-core.test.mjs` (Node), the simulated cart and shoppers, the soak |

Edits to Horizon, made on the original's files each time `theme.py` runs, each anchored on a line that
must occur exactly once (if Horizon changes, the script stops instead of guessing):

- `snippets/cart-drawer.liquid`: inside the scrolling list, the strip above the shopper's products and the
  offers panel below them (above the list, a full panel squeezed the products out of sight);
- `snippets/cart-products.liquid`: every line's remove button shows the word "Remove"; free items get the
  label and a locked quantity (`inert`, because Horizon turns cart buttons back on in the browser after every
  redraw), and their Remove declines the offer (the script removes the line and keeps the choice in the
  cart attribute `_bxgy_declined` in the same request);
- `snippets/cart-drawer.liquid` also renders `bxgy-cart-json`: the cart as JSON, so a redraw brings it back
  (with each line's offer names and the cart's savings, which drawing the next Add needs);
- `assets/product-form.js`: two edits. The add asks the script first (`window.bxgyAdd`), which sends the
  product with the free items it earns, and the cart is taken from the redrawn drawer (`window.bxgyCartFrom`)
  instead of a second request. Either one answering null leaves Horizon's own code to run;
- `layout/theme.liquid`: one line loads the offer data and the script; the Speculation Rules (pages fetched
  on hover) go at the end of `<head>`.

The look (`look.py`) rebuilds five JSON files from the original's each time: `templates/index.json` (banner,
then the offers section, then product rows that each carry an offer), `templates/collection.offers.json`
(new, from Horizon's collection template: the Offers page, with every offer before the products),
`templates/product.json` (the offers block after the buy buttons), `sections/header-group.json`
(announcement bar, linked to the Offers page) and `config/settings_data.json` (a cream and espresso palette,
Playfair Display for headings).

## Run it

```
node --test "shopify/tests/*.test.mjs"     # the rules and the queue, offline
python -m pytest -q shopify/tests          # the catalogue, the offers and the theme generator, offline
node shopify/tests/soak.mjs 50000          # 50,000 simulated shoppers; saves results/soak.json
node shopify/tests/guard_check.mjs 2000    # the same shoppers with and without the re-read rule

# Against the store (log in once: shopify store auth -s daily-brew-demo.myshopify.com --scopes ...)
python shopify/pictures.py && python shopify/seed.py && python shopify/big_range.py && python shopify/offers.py
python shopify/theme.py --publish
python shopify/check_offers.py             # needs the write_draft_orders scope
python shopify/report.py
```
