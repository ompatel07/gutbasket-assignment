# Task 2: the Shopify cart drawer, with 25 Buy X Get Y offers

A Shopify development store for the made-up brand Daily Brew, with Horizon's cart drawer reworked for
Buy X Get Y offers. Everything is in Shopify itself: Shopify's own automatic discounts do the pricing,
the theme does the drawer. There is no app and no server of ours.

- **Store:** https://daily-brew-demo.myshopify.com (a development store, so it asks for a password; it is in the email)
- **Theme:** "Horizon + Daily Brew BXGY cart" is the live theme. The untouched Horizon stays in the store
  (unpublished) for comparison.

## Try it

1. Open the store and enter the password. The **home page** opens on the offers: a banner with
   "See the offers", then **Buy more, get more**: every offer as a card (free gifts, buy more pay less, half
   price) and the coupon codes. The announcement bar names the offers and a coupon.
2. Open the **French Press**. Under **Add to cart** the page lists the offers it is part of (free mug, free tote).
   Press **Add to cart**.
3. Open the cart. Within a moment a **Daily Brew Mug** and a **Daily Brew Tote Bag** appear at **$0.00**,
   labelled "Free with your order", with their quantity buttons locked. The panel above the lines says
   "✓ Daily Brew Mug free, added for you".
4. Under it, **Get a free gift** suggests up to 3 products that each earn a free item (a hand grinder earns
   free beans, and so on), with an **Add** button. Products already in the cart are not suggested.
5. **Coupons** lists SAVE5, BREW10 and BREW15, each with "Spend $… more to unlock it" until the cart is big
   enough, then an **Apply** button. The order coupons do not stack, so applying one replaces the other; free
   shipping (FREESHIP) is entered at checkout.
6. Remove the French Press: the free items leave with it.
7. Add 2 **Instant Coffee** jars: the panel says "Add 1 more: it's free" with an **Add the free one** button.
   Add a third: Shopify takes it off.
8. Add a **Moka Pot**: the panel offers "Add Espresso Roast Beans at half price" as a button. Half-price
   items are never added for you, because you would pay for something you did not choose.
9. Open **Big range** in the menu and add any 2 single-origin lots: a free **Coffee Scoop** is added.
   That offer covers 3,736 products through one product type.
10. "All 25 Buy X Get Y offers" at the bottom of the panel lists every offer.

## What was wrong with the drawer, and what changed

Shopify applies a Buy X Get Y discount **only when the free item is already in the cart**. Horizon's
drawer knows nothing about offers, so a shopper who buys a French Press and never adds the mug never gets
the free mug. They do not even know there was one.

| | Original Horizon | This drawer |
|---|---|---|
| Buy a French Press | the mug is not in the cart: no free mug unless the shopper finds it and adds it | the mug and the tote are added at $0, in 1 background request |
| Requests when a product earns nothing | 2 (add, read the cart) | 2: nothing extra |
| Requests when a free item changes | (does not happen) | 1, and it brings back the redrawn drawer |
| How close am I to an offer? | not shown | shown for every offer in the cart, drawn by Shopify with the drawer, with a one-tap "Add 1 more" |
| Half-price offers | not shown | one-tap button |
| Free item's quantity | (not applicable) | locked; removed when the cart stops qualifying |
| What else could I add? | nothing | up to 3 products that each earn a free gift, with an Add button |
| Coupon codes | a box to type one in, if you know it | each code with how much more to spend, then one-tap Apply |
| Where are the offers? | nowhere | home page (right under the banner), each product page (under Add to cart), the announcement bar |

## The 25 offers

Shopify allows 25 active automatic discounts per store; these are all 25. The task asked for at least 10.

<!-- offers:start -->
| # | Offer | How the drawer handles it | Per order |
|---|---|---|---|
| 1 | Buy 2 instant jars, get 1 free | shows how many more to add (named products) | no limit |
| 2 | Buy 4 bags of beans, get 1 free | shows how many more to add (named products) | no limit |
| 3 | Buy 3 flavoured cold brew 6-packs, get a Classic 6-pack free | free item added by itself (named products) | 2 |
| 4 | Buy 2 Hazelnut 6-packs, get a Vanilla 6-pack free | free item added by itself (named products) | 1 |
| 5 | Buy 2 bags of beans, get paper filters free | free item added by itself (named products) | 1 |
| 6 | Buy a French Press, get a Daily Brew mug free | free item added by itself (named products) | 1 |
| 7 | Buy a pour-over dripper, get paper filters free | free item added by itself (named products) | 1 |
| 8 | Buy a moka pot, get espresso roast beans at half price | one-tap half-price button (named products) | 1 |
| 9 | Buy a cold brew jar, get a Classic 6-pack at half price | one-tap half-price button (named products) | 1 |
| 10 | Buy a hand grinder, get Medium Roast beans free | free item added by itself (named products) | 1 |
| 11 | Buy a steel tumbler, get instant coffee sticks free | free item added by itself (named products) | 1 |
| 12 | Buy the 1 kg Medium Roast, get Decaf beans free | free item added by itself (named products) | 1 |
| 13 | Buy 3 single-origin lots, get 1 free | shows how many more to add (a product type) | no limit |
| 14 | Buy 5 cold brew batches, get 1 free | shows how many more to add (a product type) | no limit |
| 15 | Buy 2 jars from the instant range, get 1 free | shows how many more to add (a product type) | no limit |
| 16 | Buy 4 boxes of drip bags, get 2 free | shows how many more to add (a product type) | no limit |
| 17 | Buy 2 single-origin lots, get a coffee scoop free | free item added by itself (a product type) | 1 |
| 18 | Buy 3 cold brew batches, get a cold brew taster free | free item added by itself (a product type) | 2 |
| 19 | Buy 2 boxes of drip bags, get bag clips free | free item added by itself (a product type) | 1 |
| 20 | Buy 3 jars from the instant range, get a drip bag sampler free | free item added by itself (a product type) | 1 |
| 21 | Buy any brewer, get a Daily Brew tote bag free | free item added by itself (a product type) | 1 |
| 22 | Buy 2 Oat Milk Cold Brew Latte 6-packs, get cork coasters free | free item added by itself (named products) | 1 |
| 23 | Buy 2 Hazelnut instant jars, get hazelnut syrup free | free item added by itself (named products) | 1 |
| 24 | Buy a Mocha cold brew 6-pack, get caramel syrup at half price | one-tap half-price button (named products) | 1 |
| 25 | Buy Araku single origin beans, get vanilla syrup at half price | one-tap half-price button (named products) | 1 |
<!-- offers:end -->

## How it stays fast with a big catalogue and many offers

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
6. **Offers on a whole product type**, like "any 2 single-origin lots", name the type, not 3,736 product
   ids. Checking a line costs the same for 4 products or 4,000, and the page carries no long id lists.
7. **One small script, loaded as a module.** It runs after the theme's own update and never blocks the drawer.
8. **Suggestions and coupons cost no request.** They are drawn in the same Liquid pass as the panel: the
   suggestions look up 5 fixed products (Shopify allows 20 such lookups a page), and a coupon's "spend $… more"
   is plain arithmetic on the cart total. Applying a coupon is one request that brings back the redrawn drawer.
9. **The home page stays light.** The offer cards are plain HTML written once by `theme.py` (no lookups on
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

## Results

All numbers below are written by `python shopify/report.py` from the files in `shopify/results/`.

<!-- results:start -->
- **Script:** one file, 15.3 KB, 5.5 KB compressed, no libraries, loaded as a module (it never blocks the page).
- **Offer data on every page:** 3.0 KB, 0.6 KB compressed, plus a few bytes per cart line.
- **Catalogue:** 34 core products and gifts, plus 10,000 of 10,000 big-range products saved and 9,947 published, 0 errors (bulk run: 25 min to save; publishing stopped by hand once most products were live; the rest stay saved but hidden).
- **Fast shoppers, simulated** (`node shopify/tests/soak.mjs 50000`): 50,000 shoppers, 1,500,000 cart requests, many of them overlapping on purpose, against the store's 19 gift offers (free and half-price). Shoppers left with a wrong free item: **0**. Requests the drawer added in this rough test: 0.408 per shopper request (184,143 adds, 92,276 updates, 335,435 re-reads after overlaps); a calm shopper causes one only when a free item changes.
- **Time to decide** what free items a cart needs: 4.4 µs for 10 lines, 13.9 µs for 50, 27.8 µs for 100 (all 19 offers, Node v24.15.0).
- **The re-read rule is needed** (`node shopify/tests/guard_check.mjs`): of the same 2,000 simulated shoppers, 34 ended with a wrong free item when the queue always trusted the cart a change brought back; 0 with the rule.
<!-- results:end -->

## Honest limits

- **Shopify's bot check.** After many scripted visits, Shopify answers scripted logins to the storefront
  password page with "Verifying your connection" (now a "Verify you are human" box). The browser scenarios
  (`check_drawer.py`) cannot run unattended while that lasts, and we did not work around it. Scripted visits
  that got through on 3 and 4 December showed: the free mug added at $0, labelled, its remove button hidden;
  the new home page and product page with no Liquid errors; a French Press added to the cart bringing the
  free mug and tote with it (3 items); and 3 suggestions drawn in the drawer's HTML. The coupon **Apply**
  button has not been pressed on the real store yet: it is tested against the simulated cart
  (`tests/bxgy-cart.test.mjs`), including the case where Shopify refuses a code and the old codes are put back.
- **Load.** Shopify runs the storefront and the cart, and load-testing Shopify's servers is not ours to do,
  so we did not. What we can load-test is our own code: the queue under 1.5 million overlapping requests,
  and the time to decide. The theme adds at most one cart request per free-item change. Shopify's time to
  draw the drawer with our panel was not measured: that needs scripted storefront visits, which the bot
  check above stops.
- **Other tabs.** A change made in another tab is picked up at the next change in this one.
- **Half-price items** need one tap, by design.
- **More than 25 offers** would need discount codes or a Shopify Function; automatic discounts stop at 25.
  The 4 coupon codes are code discounts, so they do not count towards the 25.
- **Big range publishing** was stopped by hand once most products were live (the count is under Results);
  the rest are saved in the store but hidden.
- **Prices** are in US dollars, converted from the shop's rupee prices at ₹85 to $1, because the development
  store's currency is USD. Every big-range product is a labelled sample.

## Files

| File | What it does |
|---|---|
| `catalog.py` | The products, the 10,000-product big range and the 25 offers: one list that drives everything |
| `seed.py` | Puts the core products, pictures, collections and menu into the store |
| `big_range.py` | Loads the 10,000 big-range products with two Shopify bulk operations |
| `offers.py` | Creates or updates the 25 automatic discounts and the 4 coupon codes |
| `theme.py` | Copies Horizon and makes the edits below; `--publish` makes the copy the live theme |
| `look.py` | The store's look: home page offers, product page offers, banner, announcement bar, colours and fonts |
| `theme/sections/bxgy-offers.liquid`, `theme/blocks/bxgy-product-offers.liquid` | Generated by `look.py` (kept here for review) |
| `theme/assets/bxgy-core.js` | The rules and the queue, with no browser code, so Node tests them |
| `theme/assets/bxgy-cart.js` | Connects the core to the page: Horizon's cart events and Shopify's cart API |
| `theme/snippets/*.liquid` | Generated: the offer panel and the page data (kept here for review) |
| `check_offers.py` | Prices carts in Shopify's discount engine to check every offer |
| `check_drawer.py` | The browser scenarios on the real store |
| `pictures.py` | Draws the product pictures |
| `report.py` | Writes the tables and results in this file |
| `tests/` | `test_shopify_store.py` (Python) and `bxgy-core.test.mjs` (Node), the simulated cart and shoppers, the soak |

Edits to Horizon, made on the original's files each time `theme.py` runs, each anchored on a line that
must occur exactly once (if Horizon changes, the script stops instead of guessing):

- `snippets/cart-drawer.liquid`: one line renders the offer panel above the cart lines;
- `snippets/cart-products.liquid`: free items get the label, a locked quantity (`inert`, because Horizon
  turns cart buttons back on in the browser after every redraw) and no remove button;
- `layout/theme.liquid`: one line loads the offer data and the script.

The look (`look.py`) rebuilds four JSON files from the original's each time: `templates/index.json` (banner,
then the offers section, then product rows that each carry an offer), `templates/product.json` (the offers
block after the buy buttons), `sections/header-group.json` (announcement bar) and `config/settings_data.json`
(a cream and espresso palette, Playfair Display for headings).

## Run it

```
node --test "shopify/tests/*.test.mjs"     # the rules and the queue, offline
python -m pytest -q shopify/tests          # the catalogue, the offers and the theme generator, offline
node shopify/tests/soak.mjs 50000          # 50,000 simulated shoppers; saves results/soak.json

# Against the store (log in once: shopify store auth -s daily-brew-demo.myshopify.com --scopes ...)
python shopify/pictures.py && python shopify/seed.py && python shopify/big_range.py && python shopify/offers.py
python shopify/theme.py --publish
python shopify/check_offers.py             # needs the write_draft_orders scope
python shopify/report.py
```
