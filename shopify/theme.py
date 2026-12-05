"""Builds the optimised theme: a copy of the store's Horizon theme with the Buy X Get Y cart drawer.

    python shopify/theme.py            # copies Horizon once, then uploads and patches the copy
    python shopify/theme.py --publish  # also makes the copy the store's live theme

What it changes, all on the copy (the original Horizon stays as it was, for comparison):
- snippets/bxgy-progress.liquid  NEW, generated: the offers panel under the cart lines in the drawer.
- snippets/bxgy-strip.liquid     NEW, generated: one line above the cart lines (free items, savings).
- snippets/bxgy-data.liquid      NEW, generated: the offers and the cart lines, for the script.
- snippets/bxgy-cart-json.liquid NEW, generated: the cart as JSON inside the drawer, so a redraw brings it too.
- assets/bxgy-cart.js            NEW: adds and removes free items (bxgy-cart.js with bxgy-core.js inside).
- snippets/cart-drawer.liquid    one edit: the strip above the cart lines and the panel below them.
- assets/product-form.js         two edits: an Add that earns free items sends them in the same request, and
                                 the cart comes back inside the redrawn drawer (no second request to read it).
- snippets/cart-products.liquid  five edits: every line's Remove button shows the word "Remove"; a free item is
                                 labelled, its quantity is locked, and its Remove takes it out for good (the
                                 shopper declined it: the drawer offers "Add it back").
- layout/theme.liquid            loads the data and the script; pages are fetched when a link is hovered.
- the store's look (look.py): offers on the home page and product pages, banner, announcement bar, colours.
The drawer panel also suggests products that earn a free gift, and lists the coupon codes: applied, one tap
to apply, or how much more to spend.
The edits are made on the ORIGINAL Horizon's files each time, so running again gives the same result.
Every edit is anchored on a line that occurs exactly once; if Horizon changes, this stops instead of guessing.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import look  # noqa: E402
from catalog import COUPONS, OFFERS, products  # noqa: E402
from store import core_variants, run  # noqa: E402

HERE = Path(__file__).resolve().parent
ASSETS = HERE / "theme" / "assets"
ORIGINAL = "Horizon"
NAME = "Horizon + Daily Brew BXGY cart"
MARK = "bxgy"  # every edit contains it
OLD_FILES = ["sections/bxgy-product-offers.liquid"]  # replaced by blocks/bxgy-product-offers.liquid
CORE_IMPORT = ("import { cartInHtml, codesAfter, createSyncer, formItem, formatMoney, giftOf, merge, plan, preview, readCart, "
               "refusedCode, withAdded } from './bxgy-core.js'; "
               "// theme.py puts bxgy-core.js here on upload")


def variant_ids():
    return {sku: int(gid.rsplit("/", 1)[1]) for sku, gid in core_variants().items()}


def short(title):
    return re.sub(r"\s*\(.*\)\s*$", "", title)


def liquid_text(value):
    return value.replace("'", "&#39;")


# --- generated snippets ----------------------------------------------------------------------------------
def group_json(side, ids):
    return {"type": side["type"]} if isinstance(side, dict) else {"ids": [ids[s] for s in side]}


PAGE_PRODUCT = (
    '"product": {%- if template.name == "product" and product -%}'
    '{"type": {{ product.type | json }}, "title": {{ product.title | json }}, "variants": { '  # the space keeps "{"
    '{%- for v in product.variants -%}'  # and "{%" apart: "{{%" would open an output tag
    '{%- assign bxgy_pic = v.image | default: product.featured_image -%}'
    '"{{ v.id }}": {"price": {{ v.price }}, "compare": {{ v.compare_at_price | default: "null" }}, "url": {{ v.url | json }}, '
    '"image": {%- if bxgy_pic -%}{{ bxgy_pic | image_url: width: 250 | json }}{%- else -%}null{%- endif -%}, '
    '"options": [{%- unless product.has_only_default_variant -%}{%- for value in v.options -%}'
    '[{{ product.options[forloop.index0] | json }}, {{ value | json }}]{%- unless forloop.last -%},{%- endunless -%}'
    '{%- endfor -%}{%- endunless -%}]}{%- unless forloop.last -%},{%- endunless -%}{%- endfor -%}'
    " }}{%- else -%}null{%- endif -%},\n")

# For the lines drawn at once (bxgy-cart.js, "Instant lines"): the shop's money formats as Horizon's cart uses
# them, its words in the shop's language, its icons, and the items a drawer button or a free gift can add (name,
# picture, prices), so the drawn line looks like Horizon's. Null when the shopper pays in another currency
# than the shop's: the prices here are the shop's, so the drawer then waits for Shopify as before.
INSTANT_LABELS = {"cart": "content.cart_title", "count": "accessibility.cart_count",
                  "total": "content.cart_estimated_total", "checkout": "content.checkout", "discount": "content.discount",
                  "remove": "accessibility.remove", "minus": "accessibility.decrease_quantity",
                  "plus": "accessibility.increase_quantity", "quantity": "accessibility.quantity",
                  "price": "content.price", "sale": "content.price_sale", "regular": "content.price_regular"}
INSTANT_ICONS = {"minus": "icon-minus.svg", "plus": "icon-plus.svg", "remove": "icon-delete.svg"}


def money_setting(setting):
    """The money format Horizon uses where `setting` (show the currency code) applies."""
    return (f"{{%- if settings.{setting} -%}}{{{{ shop.money_with_currency_format | strip_html | json }}}}"
            "{%- else -%}{{ shop.money_format | strip_html | json }}{%- endif -%}")


def instant_json(items):
    labels = ", ".join(f'"{k}": {{{{ \'{v}\' | t | json }}}}' for k, v in INSTANT_LABELS.items())
    icons = ", ".join(f'"{k}": {{{{ \'{v}\' | inline_asset_content | json }}}}' for k, v in INSTANT_ICONS.items())
    return ('"instant": {%- if cart.currency.iso_code == shop.currency -%}'
            "{%- capture bxgy_tax -%}{% render 'tax-info', has_discounts_enabled: settings.show_add_discount_code %}"
            "{%- endcapture -%}"
            '{"money": {{ shop.money_format | strip_html | json }}, '
            f'"money_lines": {money_setting("currency_code_enabled_cart_items")}, '
            f'"money_total": {money_setting("currency_code_enabled_cart_total")}, '
            '"tax": {{ bxgy_tax | strip_html | strip | json }}, "discount_on": {{ settings.show_add_discount_code | json }}, '
            '"installments": {{ settings.show_installments | json }}, '
            f'"labels": {{{labels}}}, "icons": {{{icons}}}, '
            '"products": ' + json.dumps(items, ensure_ascii=False, sort_keys=True) +
            "}{%- else -%}null{%- endif -%},\n")


def instant_skus():
    """The items a drawer button or a free gift can add: free and half-price items, the suggestions, and the
    items of "second one half price" and "buy N, get 1 free" offers (their free or cheaper unit shows the price
    before the discount, struck out)."""
    skus = {sku for o in OFFERS if o["kind"] == "gift" for sku in o["get"]}
    skus |= {sku for o in OFFERS if o["kind"] in ("pair", "same") and not isinstance(o["buy"], dict) for sku in o["buy"]}
    return sorted(skus | {sku for sku, _ in SUGGEST})


def cents(amount):
    return None if amount is None else round(float(amount) * 100)


def instant_products(ids):
    """{variant id: {title, handle, image, price, compare, options}} from the store, for instant_json."""
    wanted = [f"gid://shopify/ProductVariant/{ids[s]}" for s in instant_skus()]
    data = run("""query($ids: [ID!]!) { nodes(ids: $ids) { ... on ProductVariant { id price compareAtPrice
        selectedOptions { name value } image { url } product { title handle hasOnlyDefaultVariant featuredImage { url } } } } }""",
               {"ids": wanted})
    items = {}
    for v in data["nodes"]:
        product = v["product"]
        picture = (v["image"] or product["featuredImage"] or {}).get("url")
        items[v["id"].rsplit("/", 1)[1]] = {
            "title": product["title"], "handle": product["handle"], "image": storefront_image(picture),
            "price": cents(v["price"]), "compare": cents(v["compareAtPrice"]),
            "options": [] if product["hasOnlyDefaultVariant"] else [[o["name"], o["value"]] for o in v["selectedOptions"]]}
    return items


def storefront_image(url):
    """A product picture at the width the cart line uses, from the store's own address as the cart line has it
    (cdn.shopify.com/s/files/1/.../files/a.png?v=1 -> /cdn/shop/files/a.png?v=1&width=250)."""
    if not url:
        return None
    match = re.search(r"/files/([^/?]+)\?v=(\d+)", url)  # the last /files/: cdn.shopify.com/s/files/1/... has two
    if not match:
        return url + ("&" if "?" in url else "?") + "width=250"
    return f"/cdn/shop/files/{match.group(1)}?v={match.group(2)}&width=250"


def data_snippet(ids, items=None):
    """The offers and the cart lines as JSON, for the script. A "same" offer has no fixed free item: the
    script gives the customer's cheapest item of the group, so each line carries its unit price.
    `items`: instant_products(), the items drawn at once (none when not given, as in the tests)."""
    offers = [{"id": o["id"], "kind": o["kind"], "percent": o["get_percent"], "buy": group_json(o["buy"], ids),
               "buy_qty": o["buy_qty"], "get": ids[o["get"][0]] if o["kind"] == "gift" else None,
               "get_qty": o["get_qty"], "limit": o["limit"], "title": o["title"]}  # title: Shopify's name for it
              for o in OFFERS]
    return ("{%- comment -%} Generated by shopify/theme.py from shopify/catalog.py. {%- endcomment -%}\n"
            '<script type="application/json" id="bxgy-data">\n'
            '{"offers": ' + json.dumps(offers, ensure_ascii=False) + ',\n"cart": ['
            "{%- for item in cart.items -%}"
            '{"variant_id": {{ item.variant_id }}, "quantity": {{ item.quantity }}, "key": {{ item.key | json }}, '
            '"product_type": {{ item.product.type | json }}, "original_price": {{ item.original_price }}, '
            "\"gift\": {{ item.properties['_bxgy_gift'] | json }}}"
            "{%- unless forloop.last -%},{%- endunless -%}{%- endfor -%}],\n"
            # Offers whose free item the shopper removed, kept in the cart's _bxgy_declined attribute.
            '''"declined": {{ cart.attributes['_bxgy_declined'] | default: '' | split: ',' | json }},''' + "\n"
            # The theme's "add to cart animation" setting: the drawer's Add buttons use the same flying picture.
            + '"fly": {{ settings.add_to_cart_animation | json }},\n'
            # On a product page: its type and the price of each variant, so the script can work out the free
            # items an Add earns and send them in the same request; its name, pictures and options, so the
            # drawer can show the new line at once.
            + PAGE_PRODUCT + instant_json(items or {}) +
            '"coupons": ' + json.dumps([c["code"] for c in order_coupons()]) + "}\n</script>\n")


def ids_csv(skus, ids):
    return "," + ",".join(str(ids[s]) for s in skus) + ","


def in_group(side, ids):
    """A Liquid test: is `item` one of these products?"""
    if isinstance(side, dict):
        return f"item.product.type == '{liquid_text(side['type'])}'"
    return f"'{ids_csv(side, ids)}' contains key"


def half_price(offer):
    return offer["kind"] == "gift" and offer["get_percent"] < 100


def counting_loop(ids):
    """ONE pass over the cart for all 25 offers: b<n> units bought, v<n> one of those items (for "Add 1 more"),
    o<n> own units of the gift item (half-price offers only), t<n> units added as offer n's free items, and
    bxgy_in_cart, the handles of the shopper's own lines (so suggestions skip them). The line's key string
    is built once per line. bxgy_todo and bxgy_done collect the rows: offers still to reach first."""
    start = ["assign bxgy_in_cart = ','", "assign bxgy_todo = ''", "assign bxgy_done = ''",
             # offers whose free item the shopper removed (bxgy-cart.js keeps them in this cart attribute)
             "assign bxgy_declined = cart.attributes['_bxgy_declined'] | default: '' | prepend: ',' | append: ','"]
    for n, o in enumerate(OFFERS):
        start.append(f"assign b{n} = 0")
        start.append(f"assign v{n} = 0")
        start.append(f"assign t{n} = 0")
        if half_price(o):
            start.append(f"assign o{n} = 0")
    tagged = "\n".join(f"        when '{o['id']}'\n          assign t{n} = t{n} | plus: item.quantity"
                       for n, o in enumerate(OFFERS))
    counts = []
    for n, o in enumerate(OFFERS):
        counts.append(f"      if {in_group(o['buy'], ids)}\n        assign b{n} = b{n} | plus: item.quantity\n"
                      f"        assign v{n} = item.variant_id\n      endif")
        if half_price(o):
            counts.append(f"      if {in_group(o['get'], ids)}\n        assign o{n} = o{n} | plus: item.quantity\n      endif")
    body = "\n".join(counts)
    return ("  {%- liquid\n    " + "\n    ".join(start) + f"""
    for item in cart.items
      assign gift_id = item.properties['_bxgy_gift']
      if gift_id != blank
        case gift_id
{tagged}
        endcase
        continue
      endif
      assign key = ',' | append: item.variant_id | append: ','
      assign bxgy_in_cart = bxgy_in_cart | append: item.product.handle | append: ','
{body}
    endfor
  -%}}""")


# One tap adds another unit of an item the shopper already has for this offer (v<n> from the counting loop).
ADD_ONE = ('{{%- if v{n} != 0 %}} <button type="button" class="bxgy-btn" '
           'data-bxgy-add="{{{{ v{n} }}}}">{label}</button>{{% endif -%}}')

# Appends the row just captured to "Applied" or to "Almost there".
PUSH = ("{%- if done -%}{%- assign bxgy_done = bxgy_done | append: row -%}"
        "{%- else -%}{%- assign bxgy_todo = bxgy_todo | append: row -%}{%- endif -%}")

# "Get a free gift": products that start an offer, suggested in the drawer unless already in the cart.
SUGGEST = [("GR-FRP-350", "Free Daily Brew mug"), ("AC-GRND-01", "Free Medium Roast beans"),
           ("AC-TMB-500", "Free instant coffee sticks"), ("GR-POUR-02", "Free paper filters"),
           ("AC-SCL-01", "Free tote bag")]
SUGGEST_SHOWN = 3


def suggestions():
    """Up to 3 products that earn a free gift, from SUGGEST, live price and stock (all_products: 5 lookups)."""
    items = []
    for sku, gift in SUGGEST:
        h = sku.lower()
        items.append(f"""  {{%- unless bxgy_in_cart contains ',{h},' or bxgy_shown >= {SUGGEST_SHOWN} -%}}
    {{%- assign p = all_products['{h}'] -%}}
    {{%- if p.available -%}}
      {{%- assign bxgy_shown = bxgy_shown | plus: 1 -%}}
      {{%- assign pv = p.selected_or_first_available_variant -%}}
      <li class="bxgy-suggest__item">
        <img src="{{{{ p.featured_image | image_url: width: 112 }}}}" width="48" height="48" loading="lazy" alt="">
        <span class="bxgy-suggest__text">
          <a class="bxgy-suggest__name" href="{{{{ p.url }}}}">{{{{ p.title | escape }}}}</a>
          <span class="bxgy-suggest__gift">{{{{ pv.price | money }}}} &middot; + {gift}</span>
        </span>
        <button type="button" class="bxgy-btn bxgy-btn--solid" data-bxgy-add="{{{{ pv.id }}}}"
          data-bxgy-type="{{{{ p.type | escape }}}}" data-bxgy-price="{{{{ pv.price }}}}">Add</button>
      </li>
    {{%- endif -%}}
  {{%- endunless -%}}""")
    return "{%- assign bxgy_shown = 0 -%}\n{%- capture bxgy_suggest -%}\n" + "\n".join(items) + "\n{%- endcapture -%}"


def order_coupons():
    return [c for c in COUPONS if c["kind"] != "shipping"]


def coupon_rows():
    """Each order coupon: applied, ready to apply with one tap, or how much more to spend. Money in cents."""
    rows = []
    for c in order_coupons():
        cents = c["minimum"] * 100
        rows.append(f"""    <li class="bxgy-coupon{{% if bxgy_codes contains '{c['code']}' %}} bxgy-coupon--on{{% endif %}}">
      <code class="bxgy-code">{c['code']}</code>
      <span class="bxgy-coupon__what">{c['title']}</span>
      <span class="bxgy-coupon__action">
        {{%- if bxgy_codes contains '{c['code']}' -%}}&check; Applied
        {{%- elsif cart.items_subtotal_price >= {cents} -%}}<button type="button" class="bxgy-btn bxgy-btn--solid" data-bxgy-code="{c['code']}">Apply</button>
        {{%- else -%}}Spend {{{{ {cents} | minus: cart.items_subtotal_price | money }}}} more
        {{%- endif -%}}
      </span>
    </li>""")
    shipping = next((c for c in COUPONS if c["kind"] == "shipping"), None)
    note = f'\n  <p class="bxgy-note">{shipping["title"]}: code <code class="bxgy-code">{shipping["code"]}</code> at checkout.</p>' if shipping else ""
    # data-bxgy-codes: the order codes in the cart now, so Apply needs no request to find them.
    return ("{%- assign bxgy_codes = cart.cart_level_discount_applications | where: 'type', 'discount_code' | map: 'title' -%}\n"
            '<div class="bxgy-block" data-bxgy-codes="{{ bxgy_codes | join: "," | escape }}">\n'
            '  <p class="bxgy-block__title">Coupons</p>\n'
            '  <ul class="bxgy-coupons" role="list">\n' + "\n".join(rows) + "\n  </ul>" + note + "\n</div>")


def row(n, title, status, link, extra=""):
    """One offer's row, captured, then pushed to "Applied" (done: one line) or "Almost there" (with what to do).
    The title links to where the shopper buys for the offer."""
    return f"""    {{%- capture row -%}}
    <li class="bxgy-row{{% if done %}} bxgy-row--done{{% endif %}}">
      <span class="bxgy-row__title"><a href="{link}">{title}</a>{extra}</span>
      {{%- unless done -%}}<span class="bxgy-row__status">{status}</span>{{%- endunless -%}}
    </li>
    {{%- endcapture -%}}
    {PUSH}"""


def add_back(o, what):
    """The status of an offer whose free item the shopper removed, with one tap to have it again."""
    return (f'You removed the free {what}. <button type="button" class="bxgy-btn" data-bxgy-undecline="{o["id"]}">'
            "Add it back</button>")


def offer_row(n, o, ids, titles, link):
    buy, get = o["buy_qty"], o["get_qty"]
    declined = (f"      assign declined = false\n      if bxgy_declined contains ',{o['id']},'\n"
                "        assign declined = true\n      endif")
    if o["kind"] == "pair":
        # Second one half price, on this one size: every 2 units make a pair. The shopper adds both (nothing is
        # added for them, they pay for it), so an odd count gets "Add 1 more". Shopify applies the 50% itself.
        status = (f"Add 1 more: it's half price{ADD_ONE.format(n=n, label='Add 1 more')}"
                  "{%- if pairs > 0 %} (&check; {{ pairs }} at half price so far){% endif -%}")
        return f"""  {{%- if b{n} > 0 -%}}
    {{%- liquid
      assign pairs = b{n} | divided_by: 2
      assign rest = b{n} | modulo: 2
      assign done = false
      if rest == 0
        assign done = true
      endif
    -%}}
{row(n, o["title"], status, link, "{%- if done and pairs > 1 %} &times;{{ pairs }}{% endif -%}")}
  {{%- endif -%}}"""
    if o["kind"] == "same":
        # Free units are added by the script, so the cart counts them too: total = own + free.
        free_word = "they're free" if get > 1 else "it's free"
        status = (f"{{%- if declined and rest >= {buy} -%}}{add_back(o, 'one' if get == 1 else 'ones')}"
                  f"{{%- elsif rest >= {buy} -%}}Add {{{{ size | minus: rest }}}} more: {free_word}"
                  f"{ADD_ONE.format(n=n, label='Add the free one' if get == 1 else 'Add 1 more')}"
                  f"{{%- else -%}}Add {{{{ {buy} | minus: rest }}}} more to get {get} free"
                  f"{{%- if free > 0 %}} (&check; {{{{ free }}}} free so far){{% endif -%}}"
                  f"{ADD_ONE.format(n=n, label='Add 1 more')}{{%- endif -%}}")
        return f"""  {{%- if b{n} > 0 or t{n} > 0 -%}}
    {{%- liquid
      assign size = {buy + get}
      assign total = b{n} | plus: t{n}
      assign sets = total | divided_by: size
      assign rest = total | modulo: size
      assign free = sets | times: {get}
      assign done = false
      if rest == 0
        assign done = true
      endif
{declined}
    -%}}
{row(n, o["title"], status, link, "{%- if done and sets > 1 %} &times;{{ sets }}{% endif -%}")}
  {{%- endif -%}}"""
    gift = short(titles[o["get"][0]])
    cap = f"""
      if earned > {o["limit"] * get}
        assign earned = {o["limit"] * get}
      endif""" if o["limit"] else ""
    if o["get_percent"] == 100:
        done_test = "earned > 0 and declined == false"
        status = (f"{{%- if declined and earned > 0 -%}}{add_back(o, gift)}"
                  f"{{%- else -%}}Add {{{{ need }}}} more to get {gift} free" + ADD_ONE.format(n=n, label="Add 1 more")
                  + "{%- endif -%}")
    else:
        done_test = f"earned > 0 and o{n} > 0"
        status = (f'{{%- if earned > 0 -%}}<button type="button" class="bxgy-btn bxgy-btn--solid" data-bxgy-add="{ids[o["get"][0]]}">'
                  f"Add {gift} at half price</button>"
                  f"{{%- else -%}}Add {{{{ need }}}} more to get {gift} at half price{ADD_ONE.format(n=n, label='Add 1 more')}"
                  f"{{%- endif -%}}")
    return f"""  {{%- if b{n} > 0 or t{n} > 0 -%}}
    {{%- liquid
      assign earned = b{n} | divided_by: {buy} | times: {get}{cap}
      assign need = {buy} | minus: b{n}
{declined}
      assign done = false
      if {done_test}
        assign done = true
      endif
    -%}}
{row(n, o["title"], status, link)}
  {{%- endif -%}}"""


def every_offer(links):
    """All the offers by kind, each linked to where the shopper buys for it (the panel's last, folded block)."""
    parts = []
    for _, name, _, offers in look.offer_groups():
        items = "\n".join(f'        <li><a href="{links[o["id"]]}">{o["title"]}</a></li>' for o in offers)
        parts.append(f'    <p class="bxgy-all__kind">{name}</p>\n    <ul role="list">\n{items}\n    </ul>')
    return "\n".join(parts)


def progress_snippet(ids, titles, collections):
    links = {o["id"]: look.offer_link(o, collections) for o in OFFERS}
    rows = "\n".join(offer_row(n, o, ids, titles, links[o["id"]]) for n, o in enumerate(OFFERS))
    return f"""{{%- comment -%}}
  Generated by shopify/theme.py from shopify/catalog.py: do not edit by hand.
  The offers panel, drawn UNDER the cart lines (the shopper's products come first). It is rendered inside
  the cart drawer, so it arrives in the same response as the drawer itself: no extra request, and it can
  never disagree with the lines. One pass over the cart counts every offer; offers the cart has nothing
  for print nothing. Applied offers take one line each; offers still to reach say what to add.
{{%- endcomment -%}}
{{%- capture bxgy_rows -%}}
{counting_loop(ids)}
{rows}
{{%- endcapture -%}}
{suggestions()}
<div class="bxgy-panel" id="bxgy-panel" data-bxgy-progress>
  <div class="bxgy-panel__head">
    <p class="bxgy-panel__title">Offers and coupons</p>
    <a class="bxgy-panel__all" href="{look.OFFERS_PAGE}">See all {len(OFFERS)} offers &rarr;</a>
  </div>
  {{%- if bxgy_done != blank -%}}
    <div class="bxgy-block">
      <p class="bxgy-block__title">Applied to your cart</p>
      <ul class="bxgy-rows" role="list">{{{{ bxgy_done }}}}</ul>
    </div>
  {{%- endif -%}}
  {{%- if bxgy_todo != blank -%}}
    <div class="bxgy-block">
      <p class="bxgy-block__title">Almost there</p>
      <ul class="bxgy-rows" role="list">{{{{ bxgy_todo }}}}</ul>
    </div>
  {{%- endif -%}}
  {{%- if bxgy_suggest != blank -%}}
    <div class="bxgy-block">
      <p class="bxgy-block__title">Get a free gift</p>
      <ul class="bxgy-suggest" role="list">{{{{ bxgy_suggest }}}}</ul>
    </div>
  {{%- endif -%}}
{coupon_rows()}
  <details class="bxgy-all">
    <summary>All {len(OFFERS)} Buy X Get Y offers</summary>
{every_offer(links)}
  </details>
</div>

{{% stylesheet %}}
  .bxgy-panel {{
    display: grid; gap: 18px; margin-top: var(--gap-xl, 24px); padding-top: 18px;
    border-top: 1px solid rgb(var(--color-foreground-rgb) / 0.12);
    font-size: 0.875rem; line-height: 1.4;
  }}
  .bxgy-block__title {{
    margin: 0 0 8px; font-size: 0.75rem; font-weight: 600; letter-spacing: 0.06em; text-transform: uppercase;
    color: rgb(var(--color-foreground-rgb) / 0.6);
  }}
  .bxgy-rows, .bxgy-suggest, .bxgy-coupons {{ list-style: none; margin: 0; padding: 0; display: grid; gap: 6px; }}
  .bxgy-row {{ display: grid; gap: 4px; padding: 10px 12px; border-radius: 10px; background: rgb(var(--color-foreground-rgb) / 0.04); }}
  .bxgy-row__title {{ font-weight: 500; }}
  .bxgy-row__status {{ display: flex; flex-wrap: wrap; align-items: center; gap: 6px 8px; color: rgb(var(--color-foreground-rgb) / 0.75); }}
  .bxgy-row--done {{ padding: 2px 0 2px 22px; background: none; position: relative; color: #0b6a4d; }}
  .bxgy-row--done::before {{ content: "✓"; position: absolute; left: 2px; font-weight: 700; }}
  .bxgy-btn {{
    padding: 5px 12px; border: 1px solid #0b6a4d; border-radius: 999px; background: transparent; color: #0b6a4d;
    font: inherit; font-size: 0.8125rem; font-weight: 600; line-height: 1.2; cursor: pointer; white-space: nowrap;
  }}
  .bxgy-btn--solid {{ background: #0b6a4d; color: #fff; }}
  .bxgy-btn:disabled {{ opacity: 0.6; cursor: progress; }}
  .bxgy-suggest__item {{ display: grid; grid-template-columns: 48px 1fr auto; gap: 10px; align-items: center;
    padding: 6px 8px 6px 6px; border-radius: 10px; background: rgb(var(--color-foreground-rgb) / 0.04); }}
  .bxgy-suggest__item img {{ width: 48px; height: 48px; object-fit: cover; border-radius: 8px; }}
  .bxgy-suggest__text {{ display: grid; gap: 1px; min-width: 0; }}
  .bxgy-suggest__name {{ color: inherit; text-decoration: none; font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
  .bxgy-suggest__gift {{ color: #0b6a4d; font-size: 0.8125rem; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
  .bxgy-coupon {{ display: grid; grid-template-columns: auto 1fr auto; gap: 10px; align-items: center; padding: 6px 0; }}
  .bxgy-coupon + .bxgy-coupon {{ border-top: 1px dashed rgb(var(--color-foreground-rgb) / 0.15); }}
  .bxgy-coupon__what {{ color: rgb(var(--color-foreground-rgb) / 0.75); font-size: 0.8125rem; }}
  .bxgy-coupon__action {{ font-size: 0.8125rem; color: rgb(var(--color-foreground-rgb) / 0.7); text-align: right; }}
  .bxgy-coupon--on .bxgy-coupon__action {{ color: #0b6a4d; font-weight: 600; }}
  .bxgy-code {{ padding: 2px 7px; border: 1px dashed currentColor; border-radius: 6px; font-family: inherit; font-weight: 700;
    font-size: 0.75rem; letter-spacing: 0.04em; }}
  .bxgy-note {{ margin: 6px 0 0; font-size: 0.8125rem; color: rgb(var(--color-foreground-rgb) / 0.65); }}
  .bxgy-panel__head {{ display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 4px 12px; }}
  .bxgy-panel__title {{ margin: 0; font-weight: 600; font-size: 1rem; }}
  .bxgy-panel__all {{ color: #0b6a4d; font-weight: 600; text-decoration: none; }}
  .bxgy-row__title a {{ color: inherit; text-decoration: none; }}
  .bxgy-panel__all:hover, .bxgy-row__title a:hover, .bxgy-all a:hover {{ text-decoration: underline; }}
  .bxgy-all summary {{ cursor: pointer; color: rgb(var(--color-foreground-rgb) / 0.7); }}
  .bxgy-all__kind {{ margin: 10px 0 2px; font-weight: 600; }}
  .bxgy-all ul {{ margin: 0; padding-left: 18px; color: rgb(var(--color-foreground-rgb) / 0.75); }}
  .bxgy-all a {{ color: inherit; text-decoration: none; }}
  .bxgy-gift-label {{ margin: 2px 0 0; color: #0b6a4d; font-weight: 600; font-size: 0.8125rem; }}
  .bxgy-locked {{ opacity: 0.55; }}
  /* Every cart line's remove button: the bin icon and the word "Remove" (Horizon shows the icon alone). */
  .cart-items__quantity-controls .cart-items__remove {{ width: auto; min-width: var(--minimum-touch-target, 44px); gap: 4px;
    padding: 0 6px; }}
  .bxgy-remove-text {{ font-size: 0.8125rem; text-decoration: underline; text-underline-offset: 2px; }}
  /* The drawer opens the moment a product is added; an empty cart says "Adding" until the new cart is drawn. */
  .bxgy-adding .cart-drawer--empty .theme-drawer__title {{ font-size: 0; }}
  .bxgy-adding .cart-drawer--empty .theme-drawer__title::after {{ content: "Adding to your cart..."; font-size: 1.25rem; }}
  /* A drawer Add (bxgy-cart.js): the row pulses while Shopify works, then the new lines drop in with a soft
     glow and the cart heading bounces once. */
  .bxgy-suggest__item--adding {{ animation: bxgy-pulse 0.9s ease-in-out infinite; }}
  .cart-items__table-row.bxgy-just-added {{ animation: bxgy-drop 0.45s cubic-bezier(0.2, 0.8, 0.2, 1); }}
  .cart-items__table-row.bxgy-just-added > td {{ animation: bxgy-glow 1.8s ease-out; }}
  .bxgy-bump {{ transform-origin: left center; animation: bxgy-bump 0.45s ease-out; }}
  @keyframes bxgy-pulse {{ 50% {{ background-color: #dff0e6; }} }}
  @keyframes bxgy-drop {{ from {{ transform: translateY(-12px); opacity: 0.2; }} to {{ transform: none; opacity: 1; }} }}
  @keyframes bxgy-glow {{ 0%, 35% {{ background-color: #dff0e6; }} 100% {{ background-color: transparent; }} }}
  @keyframes bxgy-bump {{ 40% {{ transform: scale(1.06); }} }}
  @media (prefers-reduced-motion: reduce) {{
    .bxgy-suggest__item--adding, .bxgy-just-added, .bxgy-just-added > td, .bxgy-bump {{ animation: none; }}
  }}
  /* Instant lines (bxgy-cart.js): an Add shows in the drawer at once, in Horizon's own markup. Until Shopify's
     answer is drawn over it, a second later: an empty drawer shows the drawn lines in place of "Your cart is
     empty", the drawn lines' buttons and Check out do nothing, and Horizon's "new line" animation does not
     play a second time on the real lines. */
  .cart-drawer__inner.bxgy-instant-open > cart-items-component {{ display: none; }}
  .bxgy-instant-line .quantity-selector, .bxgy-instant-line .cart-items__remove, .bxgy-instant-line a,
  .bxgy-instant-cart .cart__checkout-button, .bxgy-instant-cart .cart-discount__summary {{ pointer-events: none; }}
  .bxgy-settling .cart-items__table-row.adding {{ animation: none; }}
{{% endstylesheet %}}
"""


def strip_snippet():
    """One line above the cart lines: the free items and the savings, and a link down to the offers panel.
    A short loop over the lines, no lookups. The script swaps its text for "Updating…" while it works."""
    return """{%- comment -%} Generated by shopify/theme.py: do not edit by hand. {%- endcomment -%}
{%- liquid
  assign bxgy_free = 0
  for item in cart.items
    if item.properties['_bxgy_gift'] != blank
      assign bxgy_free = bxgy_free | plus: item.quantity
    endif
  endfor
-%}
<a class="bxgy-strip" href="#bxgy-panel" data-bxgy-strip>
  {%- if bxgy_free > 0 -%}
    {{ bxgy_free }} free item{% if bxgy_free > 1 %}s{% endif %} added for you
  {%- else -%}
    Free gifts and coupons
  {%- endif -%}
  {%- if cart.total_discount > 0 %} &middot; you save {{ cart.total_discount | money }}{% endif -%}
  <span aria-hidden="true"> &darr;</span>
</a>

{% stylesheet %}
  .bxgy-strip {
    display: block; margin: 0 0 var(--gap-lg, 16px); padding: 9px 12px; border-radius: 10px;
    background: rgb(11 106 77 / 0.09); color: #0b6a4d; font-size: 0.875rem; font-weight: 600; text-decoration: none;
  }
  .bxgy-strip--busy { opacity: 0.7; }
{% endstylesheet %}
"""


def cart_json_snippet():
    """The cart as JSON inside the drawer. Every request that redraws the drawer (Section Rendering API) then
    brings the cart back too, so the theme does not read /cart.json again after an Add: one round trip less.
    Only the fields the theme and the script use; bxgy-core.js (cartInHtml) checks them and falls back to
    reading the cart if any is missing."""
    return ("{%- comment -%} Generated by shopify/theme.py: do not edit by hand. {%- endcomment -%}\n"
            '<script type="application/json" data-bxgy-cart>'
            '{"token": {{ cart.token | json }}, "currency": {{ cart.currency.iso_code | json }}, '
            '"item_count": {{ cart.item_count }}, "total_price": {{ cart.total_price }}, '
            '"total_discount": {{ cart.total_discount }}, "items": ['
            "{%- for item in cart.items -%}"
            '{"key": {{ item.key | json }}, "id": {{ item.variant_id }}, "variant_id": {{ item.variant_id }}, '
            '"quantity": {{ item.quantity }}, "final_line_price": {{ item.final_line_price }}, '
            '"product_type": {{ item.product.type | json }}, "original_price": {{ item.original_price }}, '
            # The offers Shopify lists under the line: a line that carries one keeps new units on a line of its own.
            '''"discounts": {{ item.line_level_discount_allocations | map: 'discount_application' | map: 'title' | json }}, '''
            """"properties": {"_bxgy_gift": {{ item.properties['_bxgy_gift'] | json }}}}"""
            "{%- unless forloop.last -%},{%- endunless -%}{%- endfor -%}]}</script>\n")


# Hover a link and Chrome fetches the page; the click then opens it at once. Only plain pages: never the cart,
# checkout, account, password or discount links (a discount link applies a code when it is opened).
PREFETCH = """{%- comment -%} bxgy: pages load on hover (Speculation Rules, Chrome and Edge). {%- endcomment -%}
    <script type="speculationrules">
      {"prefetch": [{"where": {"and": [{"href_matches": "/*"}, {"not": {"href_matches": ["/cart*", "/*/cart*", "/checkout*", "/*/checkout*", "/account*", "/*/account*", "/password*", "/discount/*", "/*/discount/*"]}}]}, "eagerness": "moderate"}]}
    </script>
  </head>"""


def cart_script():
    """bxgy-cart.js with bxgy-core.js put in place of its import: one file, one request, one cache entry."""
    cart = (ASSETS / "bxgy-cart.js").read_text(encoding="utf-8")
    core = (ASSETS / "bxgy-core.js").read_text(encoding="utf-8")
    if cart.count(CORE_IMPORT) != 1:
        sys.exit("bxgy-cart.js: the bxgy-core.js import line changed; update CORE_IMPORT in theme.py")
    return cart.replace(CORE_IMPORT, "// ---- bxgy-core.js ----\n" + core + "// ---- end of bxgy-core.js ----")


# --- the patches -------------------------------------------------------------------------------------------
GIFT_ID = "item.properties['_bxgy_gift']"
GIFT = f"{GIFT_ID} != blank"
DECLINE = '''data-bxgy-decline="{{ ''' + GIFT_ID + ''' | escape }}" data-bxgy-key="{{ item.key }}"'''
PATCHES = {
    "snippets/cart-drawer.liquid": [
        # Inside the scrolling list: the strip above the shopper's products, the offers panel below them.
        # (Above the list, the panel squeezed the products out of sight in a full cart.)
        ("{% render 'cart-products', context: 'drawer' %}",
         "{% render 'bxgy-strip' %}\n                  {% render 'bxgy-cart-json' %}"
         "\n                  {% render 'cart-products', context: 'drawer' %}"
         "\n                  {% render 'bxgy-progress' %}"),
    ],
    # Horizon's product form: an Add is one request and no cart read. bxgy-cart.js answers both calls, and
    # when it is not loaded yet (or says null) the form works exactly as Horizon wrote it.
    "assets/product-form.js": [
        # 1. When the Add earns free items, the product and its free items go in the same request.
        ("const fetchCfg = fetchConfig('javascript', { body: formData });\n\n"
         "    fetch(Theme.routes.cart_add_url, {\n"
         "      ...fetchCfg,\n"
         "      headers: {\n"
         "        ...fetchCfg.headers,\n"
         "        Accept: 'text/html',\n"
         "      },\n"
         "    })\n"
         "      .then((response) => response.json())",
         "const fetchCfg = fetchConfig('javascript', { body: formData });\n\n"
         "    // bxgy: the product and the free items it earns in one request (bxgy-cart.js), else Horizon's own.\n"
         "    (window.bxgyAdd?.(formData) ||\n"
         "      fetch(Theme.routes.cart_add_url, {\n"
         "        ...fetchCfg,\n"
         "        headers: {\n"
         "          ...fetchCfg.headers,\n"
         "          Accept: 'text/html',\n"
         "        },\n"
         "      }).then((response) => response.json()))"),
        # 2. The cart comes back inside the redrawn drawer: no second request to read it.
        ("const cart = await this.#refreshCart()\n            .then((ajaxCart) => {",
         "const cart = await (window.bxgyCartFrom?.(response) || this.#refreshCart()) // bxgy: the cart from the drawer's HTML\n"
         "            .then((ajaxCart) => {"),
    ],
    "snippets/cart-products.liquid": [
        # A free item's quantity can't be changed. Horizon turns cart buttons back on in the browser after
        # every redraw, so disabling them is not enough: `inert` makes the quantity control unusable instead,
        # and the input still sends its true quantity with the cart form. Its Remove button stays usable.
        ("{% render 'quantity-selector',",
         f'{{% if {GIFT} %}}<div class="bxgy-locked" inert>{{% endif %}}\n'
         "                    {% render 'quantity-selector',"),
        ("can_update_quantity: can_update_quantity\n                    %}",
         "can_update_quantity: can_update_quantity\n                    %}"
         f"{{% if {GIFT} %}}</div>{{% endif %}}"),
        # Remove on a free item: the script takes the line out and remembers the shopper declined the offer,
        # so the item is not added straight back. Other lines keep Horizon's own remove.
        ('on:click="/onLineItemRemove/{{ item.index | plus: 1 }}"',
         "{% if " + GIFT + " %}" + DECLINE + '{% else %}on:click="/onLineItemRemove/{{ item.index | plus: 1 }}"{% endif %}'),
        # Every line's remove button says "Remove", not only a bin icon.
        ("""<span class="visually-hidden">{{ 'accessibility.remove' | t }}</span>""",
         """<span class="bxgy-remove-text">{{ 'accessibility.remove' | t }}</span>"""),
        ("{%- if item.line_level_discount_allocations.size > 0 -%}",
         f"{{%- if {GIFT} -%}}<p class=\"bxgy-gift-label\">Free with your order</p>{{%- endif -%}}\n"
         "                      {%- if item.line_level_discount_allocations.size > 0 -%}"),
    ],
    "layout/theme.liquid": [
        ("</body>", "{% render 'bxgy-data' %}\n    <script type=\"module\" src=\"{{ 'bxgy-cart.js' | asset_url }}\"></script>\n  </body>"),
        ("</head>", PREFETCH),
    ],
}


def patched(name, text):
    if MARK in text:
        sys.exit(f"{name}: the original Horizon already has our edits; it should stay untouched. Stopping.")
    for anchor, replacement in PATCHES[name]:
        if text.count(anchor) != 1:
            sys.exit(f"{name}: expected '{anchor}' exactly once, found {text.count(anchor)}. Horizon changed; stopping.")
        text = text.replace(anchor, replacement)
    return text


# --- the store -----------------------------------------------------------------------------------------------
def themes():
    return run("""query { themes(first: 20) { nodes { id name role } } }""")["themes"]["nodes"]


def theme_copy(all_themes):
    for theme in all_themes:
        if theme["name"] == NAME:
            return theme["id"]
    original = next(t for t in all_themes if t["name"] == ORIGINAL)
    made = run("""mutation($id: ID!, $name: String) { themeDuplicate(id: $id, name: $name) {
        newTheme { id name } userErrors { field message } } }""", {"id": original["id"], "name": NAME}, mutation=True)
    print("copied", original["name"], "to", NAME)
    return made["themeDuplicate"]["newTheme"]["id"]


def read(theme, names):
    data = run("""query($id: ID!, $names: [String!]) { theme(id: $id) { files(filenames: $names, first: 20) {
        nodes { filename body { ... on OnlineStoreThemeFileBodyText { content } } } } } }""", {"id": theme, "names": names})
    return {f["filename"]: f["body"]["content"] for f in data["theme"]["files"]["nodes"]}


def upload(theme, files):
    run("""mutation($id: ID!, $files: [OnlineStoreThemeFilesUpsertFileInput!]!) { themeFilesUpsert(themeId: $id, files: $files) {
        upsertedThemeFiles { filename } userErrors { field message } } }""",
        {"id": theme, "files": [{"filename": n, "body": {"type": "TEXT", "value": v}} for n, v in files.items()]}, mutation=True)


def main():
    ids = variant_ids()
    titles = {p["sku"]: p["title"] for p in products()}
    all_themes = themes()
    original = next(t["id"] for t in all_themes if t["name"] == ORIGINAL)
    theme = theme_copy(all_themes)
    generated = {
        "snippets/bxgy-progress.liquid": progress_snippet(ids, titles, look.collection_handles()),
        "snippets/bxgy-strip.liquid": strip_snippet(),
        "snippets/bxgy-data.liquid": data_snippet(ids, instant_products(ids)),
        "snippets/bxgy-cart-json.liquid": cart_json_snippet(),
        "assets/bxgy-cart.js": cart_script(),
    }
    for name, text in generated.items():  # keep a copy of the generated snippets, for review and the tests
        if name.startswith("snippets/"):
            (HERE / "theme" / name).write_text(text, encoding="utf-8", newline="\n")
    originals = read(original, list(PATCHES) + look.JSON_FILES)
    if len(originals) != len(PATCHES) + len(look.JSON_FILES):
        sys.exit(f"could not read {sorted(set(PATCHES) | set(look.JSON_FILES) - set(originals))} from {ORIGINAL}")
    changes = {name: patched(name, originals[name]) for name in PATCHES}
    decorated = look.files(originals, look.core_products())
    ours = {n: t for n, t in decorated.items() if n.endswith(".liquid")}  # new sections and blocks
    for name, text in ours.items():  # a copy for review, like the snippets
        (HERE / "theme" / name).parent.mkdir(exist_ok=True)
        (HERE / "theme" / name).write_text(text, encoding="utf-8", newline="\n")
    # Sections and blocks before the templates that use them: Shopify checks that their types exist.
    upload(theme, {**generated, **ours})
    upload(theme, {**changes, **{n: t for n, t in decorated.items() if n not in ours}})
    print("uploaded:", ", ".join(list(generated) + list(changes) + list(decorated)))
    gone = [n for n in OLD_FILES if read(theme, [n])]
    if gone:
        run("""mutation($id: ID!, $files: [String!]!) { themeFilesDelete(themeId: $id, files: $files) {
            deletedThemeFiles { filename } userErrors { field message } } }""", {"id": theme, "files": gone}, mutation=True)
        print("removed:", ", ".join(gone))
    theme_number = theme.rsplit("/", 1)[1]
    print(f"preview: https://daily-brew-demo.myshopify.com/?preview_theme_id={theme_number}")
    if "--publish" in sys.argv:
        run("""mutation($id: ID!) { themePublish(id: $id) { theme { id role } userErrors { field message } } }""",
            {"id": theme}, mutation=True)
        print("published as the live theme")


if __name__ == "__main__":
    main()
