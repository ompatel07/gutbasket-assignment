"""The store's look, on the optimised theme: offers on the home page and on product pages, the banner, the
announcement bar, colours and fonts. Used by theme.py; all of it is generated from catalog.py.

- sections/bxgy-offers.liquid          NEW: "Buy more, get more", every offer as a card, by kind, with jump links
- blocks/bxgy-product-offers.liquid    NEW: on a product page, under the buy buttons, the offers that product is part of
- templates/index.json                 the home page: banner, offers, then product rows that each carry an offer
- templates/collection.offers.json     NEW: the Offers page (the Offers collection, in the menu): every offer, then
                                       the products that take part
- templates/product.json               the product page: the offers block in the product column
- sections/header-group.json           the announcement bar: the offers and a coupon, linked to the Offers page
- config/settings_data.json            a coffee palette (cream, espresso brown) and a serif for headings
The JSON files are rebuilt from the ORIGINAL Horizon's each time, so running again gives the same result.
"""
import copy
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from catalog import COUPONS, OFFERS, handle, products  # noqa: E402
from pictures import HERO, range_picture  # noqa: E402
from store import run  # noqa: E402

JSON_FILES = ["templates/index.json", "templates/product.json", "templates/collection.json", "sections/header-group.json",
              "config/settings_data.json"]
PALETTE = {"background": "#FBF7F1", "foreground": "#2B1D14", "color1": "#5C4A3D", "color2": "#E6D9C7"}
HEADING_FONT = "playfair_display_n7"


# --- what the store holds ------------------------------------------------------------------------------
def core_products():
    """{sku: {handle, title, image, variant}} for the core range and the gifts. A product in several sizes gives
    one entry per size, titled "Product (size)"."""
    data = run("""query { products(first: 100, query: "tag_not:'Big range'") { nodes { handle title
        featuredMedia { preview { image { url } } } variants(first: 10) { nodes { id sku title } } } } }""")
    out = {}
    for p in data["products"]["nodes"]:
        image = ((p.get("featuredMedia") or {}).get("preview") or {}).get("image") or {}
        for v in p["variants"]["nodes"]:
            title = p["title"] if v["title"] == "Default Title" else f"{p['title']} ({v['title']})"
            out[v["sku"]] = {"handle": p["handle"], "title": title, "image": image.get("url"),
                             "variant": int(v["id"].rsplit("/", 1)[1])}
    return out


def file_url(filename_stem):
    found = run("""query($q: String!) { files(first: 1, query: $q) { nodes { ... on MediaImage { image { url } } } } }""",
                {"q": f"filename:{filename_stem}"})["files"]["nodes"]
    return found[0]["image"]["url"] if found and found[0].get("image") else None


def hero_reference():
    """The banner in Shopify's files (uploaded once), as a theme setting value."""
    if not file_url(HERO.stem):
        from seed import upload
        run("""mutation($files: [FileCreateInput!]!) { fileCreate(files: $files) { files { id } userErrors { field message } } }""",
            {"files": [{"originalSource": upload(HERO), "contentType": "IMAGE", "alt": "Daily Brew"}]}, mutation=True)
    return f"shopify://shop_images/{HERO.name}"


def collection_handles():
    return {c["title"]: c["handle"] for c in run("""query { collections(first: 50) { nodes { title handle } } }""")["collections"]["nodes"]}


def short(title):
    return re.sub(r"\s*\(.*\)\s*$", "", title)


def sized(url, width):
    return f"{url}{'&' if '?' in url else '?'}width={width}" if url else ""


# --- the home page offers -------------------------------------------------------------------------------
def offer_link(offer, collections):
    """Where a shopper buys for an offer: the product's page, or the collection of its product type."""
    buy = offer["buy"]
    if isinstance(buy, dict):
        return f"/collections/{collections[buy['type']]}"
    if len(buy) == 1:
        return f"/products/{handle(buy[0])}"
    types = {p["sku"]: p["type"] for p in products()}
    return f"/collections/{collections[types[buy[0]]]}"


def card(offer, shop, collections, range_images):
    """Where an offer's card links to, its picture and its words."""
    types = {p["sku"]: p["type"] for p in products()}
    buy = offer["buy"]
    link = offer_link(offer, collections)
    if isinstance(buy, dict):
        label = buy["type"]
        prefix = next((k for k, v in BIG_PREFIX.items() if v == buy["type"]), None)
        image = range_images.get(prefix) or next((p["image"] for s, p in shop.items() if types.get(s) == buy["type"]), "")
    elif len(buy) == 1:
        p = shop[buy[0]]
        label, image = short(p["title"]), p["image"]
    else:
        label, image = types[buy[0]], shop[buy[0]]["image"]
    if not image and isinstance(offer["get"], list):  # no picture of what to buy: show the gift
        image = shop[offer["get"][0]]["image"]
    if offer["kind"] == "pair":
        label = shop[buy[0]]["title"]  # with its size: "Daily Brew Coffee Jar (100 g)"
        badge = "2nd one half price"
    elif offer["kind"] == "same":
        badge = f"Buy {offer['buy_qty']}, get {offer['get_qty']} free"
    else:
        gift = short(shop[offer["get"][0]]["title"])
        badge = f"Free: {gift}" if offer["get_percent"] == 100 else f"Half price: {gift}"
    return {"link": link, "label": label, "image": image, "badge": badge, "title": offer["title"]}


BIG_PREFIX = {"LOT": "Single-origin lots", "BAT": "Cold brew batches", "JAR": "Instant range", "DRP": "Drip bags"}


OFFERS_PAGE = "/collections/offers"  # the Offers collection (seed.py), shown with templates/collection.offers.json
PREVIEW = 6  # cards per kind of offer on the home page; the Offers page shows every one


def offer_groups():
    """[(anchor, name, note, offers)]: the four kinds of offer, in the order the pages show them."""
    return [("bxgy-pairs", "Second one half price", "two of the same size",
             [o for o in OFFERS if o["kind"] == "pair"]),
            ("bxgy-free-gifts", "Free gifts", "added to your cart by themselves",
             [o for o in OFFERS if o["kind"] == "gift" and o["get_percent"] == 100]),
            ("bxgy-buy-more", "Buy more, pay less", "the free ones are added for you",
             [o for o in OFFERS if o["kind"] == "same"]),
            ("bxgy-half-price", "Half price", "one tap in the cart",
             [o for o in OFFERS if o["kind"] == "gift" and o["get_percent"] == 50])]


def offers_section(shop, collections, range_images):
    """Every offer as a card, by kind, with links to jump to each kind. Setting "layout": "preview" (home page:
    the first few of each kind and "See all") or "all" (the Offers page)."""
    every = '{% if section.settings.layout == "all" %}'  # no whitespace control: it would eat the spaces in class=""
    rows, nav = [], []
    for anchor, name, note, offers in offer_groups():
        cards = []
        for number, offer in enumerate(offers):
            c = card(offer, shop, collections, range_images)
            img = (f'<img src="{sized(c["image"], 360)}" srcset="{sized(c["image"], 360)} 360w, {sized(c["image"], 720)} 720w" '
                   f'sizes="(min-width: 750px) 220px, 58vw" width="360" height="360" loading="lazy" alt="{c["label"]}">'
                   if c["image"] else "")
            more = " bxgy-card--more" if number >= PREVIEW else ""
            cards.append(f"""      <li class="bxgy-card{more}">
        <a class="bxgy-card__link" href="{c['link']}">
          <span class="bxgy-card__media">{img}<span class="bxgy-card__badge">{c['badge']}</span></span>
          <span class="bxgy-card__title">{c['title']}</span>
          <span class="bxgy-card__cta">Shop {c['label']}&nbsp;&rarr;</span>
        </a>
      </li>""")
        see_all = (f'{every}{{% else %}}<a class="bxgy-home__see-all" href="{OFFERS_PAGE}#{anchor}">'
                   f"See all {len(offers)} &rarr;</a>{{% endif %}}" if len(offers) > PREVIEW else "")
        rows.append(f"""  <div class="bxgy-home__group" id="{anchor}">
    <div class="bxgy-home__group-head">
      <h3 class="bxgy-home__group-title">{name} <span>{len(offers)} offers, {note}</span></h3>
      {see_all}
    </div>
    <ul class="bxgy-home__row" role="list">
{chr(10).join(cards)}
    </ul>
  </div>""")
        nav.append(f'<a href="#{anchor}">{name} <span>{len(offers)}</span></a>')
    nav.append(f'<a href="#bxgy-coupons">Coupon codes <span>{len(COUPONS)}</span></a>')
    coupons = "\n".join(f'      <li class="bxgy-home__coupon"><code>{c["code"]}</code> {c["title"]}</li>' for c in COUPONS)
    nav_links = "\n    ".join(nav)
    return f"""{{%- comment -%}} Generated by shopify/theme.py (look.py) from shopify/catalog.py: do not edit by hand. {{%- endcomment -%}}
<section class="bxgy-home page-width{every} bxgy-home--all{{% endif %}}" id="offers" aria-labelledby="bxgy-home-title">
  <div class="bxgy-home__head">
    <p class="bxgy-home__kicker">{len(OFFERS)} offers, live now</p>
    <h2 class="bxgy-home__title" id="bxgy-home-title">Buy more, get more</h2>
    <p class="bxgy-home__lead">Free gifts drop into your cart by themselves, and come out again if the cart stops qualifying.
      Half-price extras are one tap away in the cart.</p>
  </div>
  <nav class="bxgy-home__nav" aria-label="Kinds of offer">
    {nav_links}
    {every}{{% else %}}<a class="bxgy-home__nav-all" href="{OFFERS_PAGE}">See all {len(OFFERS)} offers &rarr;</a>{{% endif %}}
  </nav>
{chr(10).join(rows)}
  <div class="bxgy-home__coupons" id="bxgy-coupons">
    <h3 class="bxgy-home__group-title">Coupon codes <span>the cart shows how much more to spend</span></h3>
    <ul class="bxgy-home__coupon-list" role="list">
{coupons}
    </ul>
  </div>
</section>

{{% stylesheet %}}
  .bxgy-home {{ box-sizing: border-box; width: min(100%, var(--page-width, 1440px)); margin-inline: auto;
    padding: 56px var(--page-margin, 20px) 40px; }}
  .bxgy-home__head {{ max-width: 680px; margin-bottom: 28px; }}
  .bxgy-home__kicker {{ margin: 0 0 6px; font-size: 0.8125rem; letter-spacing: 0.08em; text-transform: uppercase; color: #0b6a4d; font-weight: 600; }}
  .bxgy-home__title {{ margin: 0 0 10px; }}
  .bxgy-home__lead {{ margin: 0; color: rgb(var(--color-foreground-rgb) / 0.75); }}
  .bxgy-home__nav {{ display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin: 0 0 4px; }}
  .bxgy-home__nav a {{ padding: 7px 14px; border-radius: 999px; border: 1px solid rgb(var(--color-foreground-rgb) / 0.2);
    color: inherit; text-decoration: none; font-size: 0.875rem; font-weight: 600; }}
  .bxgy-home__nav a span {{ margin-left: 4px; font-weight: 400; color: rgb(var(--color-foreground-rgb) / 0.6); }}
  .bxgy-home__nav a:hover {{ border-color: #0b6a4d; color: #0b6a4d; }}
  .bxgy-home__nav .bxgy-home__nav-all {{ border-color: #0b6a4d; background: #0b6a4d; color: #fff; }}
  .bxgy-home__nav .bxgy-home__nav-all:hover {{ color: #fff; }}
  .bxgy-home__group, .bxgy-home__coupons {{ scroll-margin-top: 96px; }}
  .bxgy-home__group {{ margin-top: 28px; }}
  .bxgy-home__group-head {{ display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 4px 16px;
    margin: 0 0 12px; }}
  .bxgy-home__group-head .bxgy-home__group-title {{ margin: 0; }}
  .bxgy-home__see-all {{ color: #0b6a4d; font-weight: 600; font-size: 0.875rem; text-decoration: none; white-space: nowrap; }}
  .bxgy-home__see-all:hover {{ text-decoration: underline; }}
  .bxgy-home__group-title {{ margin: 0 0 12px; font-size: 1.125rem; }}
  .bxgy-home__group-title span {{ font-family: var(--font-body--family); font-weight: 400; font-size: 0.875rem;
    color: rgb(var(--color-foreground-rgb) / 0.65); margin-left: 6px; }}
  /* Phones: on the home page each kind is one row to swipe; on the Offers page, two cards a row. */
  .bxgy-home__row {{ list-style: none; margin: 0; padding: 0 0 10px; display: grid; grid-auto-flow: column;
    grid-auto-columns: minmax(200px, 220px); gap: 14px; overflow-x: auto; scroll-snap-type: x mandatory;
    overscroll-behavior-x: contain; scrollbar-width: thin; }}
  .bxgy-home--all .bxgy-home__row {{ grid-auto-flow: row; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; overflow: visible; }}
  /* Wider screens: every card in view, no sideways scrolling. The home page shows the first few of each kind. */
  @media (min-width: 750px) {{
    .bxgy-home__row, .bxgy-home--all .bxgy-home__row {{ grid-auto-flow: row; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr));
      gap: 14px; overflow: visible; }}
  }}
  .bxgy-home:not(.bxgy-home--all) .bxgy-card--more {{ display: none; }}
  .bxgy-card {{ scroll-snap-align: start; }}
  .bxgy-card__link {{ display: grid; gap: 6px; height: 100%; padding: 10px; border-radius: 14px; text-decoration: none;
    color: inherit; background: rgb(var(--color-foreground-rgb) / 0.04); border: 1px solid rgb(var(--color-foreground-rgb) / 0.08);
    transition: transform 0.15s ease, box-shadow 0.15s ease; }}
  .bxgy-card__link:hover {{ transform: translateY(-2px); box-shadow: 0 8px 20px rgb(43 29 20 / 0.12); }}
  .bxgy-card__media {{ position: relative; display: block; aspect-ratio: 1; border-radius: 10px; overflow: hidden; background: #f1e6da; }}
  .bxgy-card__media img {{ width: 100%; height: 100%; object-fit: cover; display: block; }}
  .bxgy-card__badge {{ position: absolute; left: 8px; top: 8px; right: 8px; width: fit-content; padding: 4px 9px; border-radius: 999px;
    background: #0b6a4d; color: #fff; font-size: 0.75rem; font-weight: 600; line-height: 1.3; }}
  .bxgy-card__title {{ font-weight: 600; font-size: 0.9375rem; line-height: 1.3; }}
  .bxgy-card__cta {{ font-size: 0.8125rem; color: rgb(var(--color-foreground-rgb) / 0.7); }}
  .bxgy-home__coupons {{ margin-top: 28px; }}
  .bxgy-home__coupon-list {{ list-style: none; margin: 0; padding: 0; display: flex; flex-wrap: wrap; gap: 10px; }}
  /* Not .bxgy-coupon: the cart drawer uses that name, and Shopify puts every theme stylesheet on every page. */
  .bxgy-home__coupon {{ padding: 8px 14px; border-radius: 999px; border: 1px dashed rgb(var(--color-foreground-rgb) / 0.35); font-size: 0.875rem; }}
  .bxgy-home__coupon code {{ font-weight: 700; margin-right: 6px; font-family: inherit; letter-spacing: 0.04em; }}
  @media (prefers-reduced-motion: reduce) {{ .bxgy-card__link {{ transition: none; }} .bxgy-card__link:hover {{ transform: none; }} }}
{{% endstylesheet %}}

{{% schema %}}
{{"name": "Daily Brew offers", "tag": "div", "settings": [
  {{"type": "select", "id": "layout", "label": "Show", "default": "preview", "options": [
    {{"value": "preview", "label": "The first {PREVIEW} of each kind, with See all"}},
    {{"value": "all", "label": "Every offer"}}]}}],
 "presets": [{{"name": "Daily Brew offers"}}]}}
{{% endschema %}}
"""


# --- the product page offers ----------------------------------------------------------------------------
def product_offers_block(shop, collections):
    """A theme block for the product column, placed right under the buy buttons."""
    handles = {sku: p["handle"] for sku, p in shop.items()}
    rows = []
    for offer in OFFERS:
        buy = offer["buy"]
        if isinstance(buy, dict):
            test = f"product.type == '{buy['type']}'"
        else:
            test = f"',{','.join(handles[s] for s in buy)},' contains bxgy_key"
        if offer["kind"] == "pair":
            what = "2nd one half price"
        elif offer["kind"] == "same":
            what = f"Buy {offer['buy_qty']}, get {offer['get_qty']} free"
        else:
            gift = short(shop[offer["get"][0]]["title"])
            what = f"Free {gift}" if offer["get_percent"] == 100 else f"{gift} at half price"
        rows.append(f"""  {{%- if {test} -%}}<li class="bxgy-pdp__offer"><strong>{what}</strong><span>{offer['title']}</span></li>{{%- endif -%}}""")
        if offer["kind"] == "gift":  # on the gift's own page: how to get it, with a link to what earns it
            rows.append(f"""  {{%- if product.handle == '{handles[offer['get'][0]]}' -%}}<li class="bxgy-pdp__offer bxgy-pdp__offer--gift">"""
                        f"""<strong>{'Get it free' if offer['get_percent'] == 100 else 'Get it at half price'}</strong>"""
                        f"""<a href="{offer_link(offer, collections)}">{offer['title']}&nbsp;&rarr;</a></li>{{%- endif -%}}""")
    body = "\n".join(rows)
    return f"""{{%- comment -%}} Generated by shopify/theme.py (look.py) from shopify/catalog.py: do not edit by hand.
  The offers this product is part of. No lookups: plain tests on the product's handle and type. {{%- endcomment -%}}
{{%- assign bxgy_key = ',' | append: product.handle | append: ',' -%}}
{{%- capture bxgy_rows -%}}
{body}
{{%- endcapture -%}}
{{%- if bxgy_rows != blank -%}}
  <div class="bxgy-pdp" {{{{ block.shopify_attributes }}}}>
    <p class="bxgy-pdp__title">Offers with this product</p>
    <ul class="bxgy-pdp__list" role="list">{{{{ bxgy_rows }}}}</ul>
    <p class="bxgy-pdp__note">Free items are added to your cart by themselves. <a href="{OFFERS_PAGE}">See all {len(OFFERS)} offers</a></p>
  </div>
{{%- endif -%}}

{{% stylesheet %}}
  .bxgy-pdp {{ width: 100%; }}
  .bxgy-pdp__title {{ margin: 0 0 10px; font-weight: 600; }}
  .bxgy-pdp__list {{ list-style: none; margin: 0; padding: 0; display: grid; gap: 8px; max-width: 640px; }}
  .bxgy-pdp__offer {{ display: grid; gap: 2px; padding: 10px 14px; border-radius: 12px; background: rgb(11 106 77 / 0.08);
    border-left: 4px solid #0b6a4d; }}
  .bxgy-pdp__offer strong {{ color: #0b6a4d; }}
  .bxgy-pdp__offer--gift {{ background: rgb(var(--color-foreground-rgb) / 0.05); border-left-color: #c8962e; }}
  .bxgy-pdp__offer--gift strong {{ color: inherit; }}
  .bxgy-pdp__offer a {{ color: inherit; }}
  .bxgy-pdp__note {{ margin: 10px 0 0; font-size: 0.875rem; color: rgb(var(--color-foreground-rgb) / 0.7); }}
{{% endstylesheet %}}

{{% schema %}}
{{"name": "Daily Brew product offers", "settings": [], "presets": [{{"name": "Daily Brew product offers"}}]}}
{{% endschema %}}
"""


# --- the JSON files -------------------------------------------------------------------------------------
def parse(text):
    """A theme JSON file, without the comment Shopify puts on top."""
    return json.loads(text[text.index("*/") + 2:] if text.lstrip().startswith("/*") else text)


def product_row(template, key, collection, heading, count=4):
    section = copy.deepcopy(template)
    section["settings"].update({"collection": collection, "max_products": count, "columns": 4, "layout_type": "grid"})
    header = section["blocks"]["static-header"]["blocks"]
    for block in header.values():
        if block["type"] == "_product-list-text":
            block["settings"]["text"] = f"<h3>{heading}</h3>"
    return key, section


def home(index, hero_image):
    sections = index["sections"]
    hero_key = next(k for k, v in sections.items() if v["type"] == "hero")
    list_key = next(k for k, v in sections.items() if v["type"] == "product-list")
    hero = sections[hero_key]
    hero["settings"].update({"image_1": hero_image, "horizontal_alignment_flex_direction_column": "flex-start",
                             "vertical_alignment_flex_direction_column": "center", "overlay_color": "#1212121f",
                             "section_height": "medium"})
    text_key = next(k for k, v in hero["blocks"].items() if v["type"] == "text")
    button_key = next(k for k, v in hero["blocks"].items() if v["type"] == "button")
    hero["blocks"][text_key]["settings"].update({"text": "<p>Coffee, made easy</p>", "type_preset": "h1"})
    lead = copy.deepcopy(hero["blocks"][text_key])
    lead["settings"].update({"text": f"<p>{len(OFFERS)} offers live. Free gifts drop into your cart by themselves.</p>",
                             "type_preset": "paragraph", "font_size": "1.125rem"})
    offers_button = copy.deepcopy(hero["blocks"][button_key])
    offers_button["settings"].update({"label": "See the offers", "link": "/#offers",
                                      "custom_button_background": "{{ settings.color_palette.background }}",
                                      "custom_button_text": "{{ settings.color_palette.foreground }}"})
    hero["blocks"].update({"bxgy_lead": lead, "bxgy_offers_button": offers_button})
    hero["block_order"] = [text_key, "bxgy_lead", "bxgy_offers_button", button_key]
    template = sections[list_key]
    rows = [product_row(template, "bxgy_brewers", "brewers", "Brewers: a free mug or filters, or half-price extras"),
            product_row(template, "bxgy_cold_brew", "cold-brew", "Cold brew: buy 2 Hazelnut or 2 concentrates, get 1 free"),
            product_row(template, "bxgy_beans", "coffee-beans", "Beans: buy 4 Dark Roast or 3 House Blend, get 1 free"),
            product_row(template, "bxgy_lots", "single-origin-lots", "From the big range: buy 2 single-origin lots, get a free scoop", 8)]
    new = {hero_key: hero, "bxgy_offers": {"type": "bxgy-offers", "settings": {"layout": "preview"}}}
    new.update(dict(rows))
    index["sections"] = new
    index["order"] = list(new)
    return index


def offers_page(collection):
    """The Offers collection's page: Horizon's collection title, then every offer by kind, then its products."""
    sections = collection["sections"]
    header = next(k for k, v in sections.items() if v["type"] == "section")
    main = next(k for k, v in sections.items() if v["type"] == "main-collection")
    collection["sections"] = {header: sections[header], "bxgy_offers": {"type": "bxgy-offers", "settings": {"layout": "all"}},
                              main: sections[main]}
    collection["order"] = [header, "bxgy_offers", main]
    return collection


def product_page(product):
    """The offers block goes into the product column, right after the buy buttons (where the eye already is)."""
    main = next(v for v in product["sections"].values() if v["type"] == "product-information")
    details = next(v for v in main["blocks"].values() if v["type"] == "_product-details")
    details["blocks"]["bxgy_product_offers"] = {"type": "bxgy-product-offers", "settings": {}}
    order = [k for k in details["block_order"] if k != "bxgy_product_offers"]
    buy = next(k for k in order if details["blocks"][k]["type"] == "buy-buttons")
    order.insert(order.index(buy) + 1, "bxgy_product_offers")
    details["block_order"] = order
    return product


def announcements(header):
    bar = next(v for v in header["sections"].values() if v["type"] == "header-announcements")
    first_key = bar["block_order"][0]
    first = bar["blocks"][first_key]
    first["settings"]["text"] = f"{len(OFFERS)} offers live: free gifts are added to your cart by themselves"
    first["settings"]["link"] = OFFERS_PAGE
    coupon = copy.deepcopy(first)
    coupon["settings"]["text"] = "Coupon BREW10: 10% off orders over $50"
    coupon["settings"]["link"] = f"{OFFERS_PAGE}#bxgy-coupons"
    bar["blocks"]["bxgy_coupon"] = coupon
    bar["block_order"] = [first_key, "bxgy_coupon"]
    return header


def settings(data):
    current = data["current"]
    if isinstance(current, str):  # a preset's name: start from that preset's values
        current = copy.deepcopy(data["presets"][current])
        data["current"] = current
    current["color_palette"] = dict(PALETTE)
    current["type_heading_font"] = HEADING_FONT
    current["auto_open_cart_drawer"] = True  # the cart drawer slides in by itself when a product is added
    current["add_to_cart_animation"] = False  # its picture flying to the cart icon competed with the drawer sliding in
    return data


def files(originals, shop):
    """{filename: new text} for the theme copy, from the original Horizon's files."""
    collections = collection_handles()
    range_images = {prefix: file_url(range_picture(prefix).stem) for prefix in BIG_PREFIX}
    return {
        "sections/bxgy-offers.liquid": offers_section(shop, collections, range_images),
        "blocks/bxgy-product-offers.liquid": product_offers_block(shop, collections),
        "templates/index.json": json.dumps(home(parse(originals["templates/index.json"]), hero_reference()), indent=2),
        "templates/collection.offers.json": json.dumps(offers_page(parse(originals["templates/collection.json"])), indent=2),
        "templates/product.json": json.dumps(product_page(parse(originals["templates/product.json"])), indent=2),
        "sections/header-group.json": json.dumps(announcements(parse(originals["sections/header-group.json"])), indent=2),
        "config/settings_data.json": json.dumps(settings(parse(originals["config/settings_data.json"])), indent=2),
    }
