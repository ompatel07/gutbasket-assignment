"""Offline checks of the Shopify store setup: the catalogue, the 25 offers and the theme generator.
No store and no network: `python -m pytest -q shopify/tests` (the JavaScript has its own tests:
`node --test "shopify/tests/*.test.mjs"`)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import catalog  # noqa: E402
import theme  # noqa: E402

PRODUCT_SKUS = {p["sku"] for p in catalog.products()}
GROUP_TYPES = set(catalog.TYPES.values()) | set(catalog.BIG_TYPES.values())
IDS = {sku: 1000 + n for n, sku in enumerate(sorted(PRODUCT_SKUS))}
TITLES = {p["sku"]: p["title"] for p in catalog.products()}


def test_the_store_runs_25_offers_the_most_shopify_allows():
    assert len(catalog.OFFERS) == 25


def test_offer_ids_and_titles_are_unique():
    assert len({o["id"] for o in catalog.OFFERS}) == 25
    assert len({o["title"] for o in catalog.OFFERS}) == 25  # offers.py finds existing discounts by title


@pytest.mark.parametrize("offer", catalog.OFFERS, ids=lambda o: o["id"])
def test_every_offer_names_real_products_or_types(offer):
    for side in (offer["buy"], offer["get"]):
        if isinstance(side, dict):
            assert side["type"] in GROUP_TYPES
        else:
            assert side and set(side) <= PRODUCT_SKUS


@pytest.mark.parametrize("offer", [o for o in catalog.OFFERS if o["kind"] == "gift"], ids=lambda o: o["id"])
def test_a_gift_offer_gives_one_product_that_does_not_earn_itself(offer):
    assert isinstance(offer["get"], list) and len(offer["get"]) == 1
    assert offer["get"][0] not in catalog.skus(offer["buy"])
    if isinstance(offer["buy"], dict):  # the gift is not a product of the type that earns it
        gift_type = next(p["type"] for p in catalog.products() if p["sku"] == offer["get"][0])
        assert gift_type != offer["buy"]["type"]


def test_every_product_in_an_offer_is_in_stock():
    # A sold-out item that earns a gift, or a sold-out gift, makes an offer nobody can get.
    stock = {p["sku"]: p["stock"] for p in catalog.products()}
    named = {s for o in catalog.OFFERS for side in (o["buy"], o["get"]) for s in catalog.skus(side)}
    assert [s for s in sorted(named) if stock[s] <= 0] == []


def test_only_free_or_half_price_items():
    assert {o["get_percent"] for o in catalog.OFFERS} <= {50, 100}


def offer_items(offer):
    """What an offer touches: the SKUs it names, and the product types it covers whole."""
    found = set()
    for side in (offer["buy"], offer["get"]):
        found |= {side["type"]} if isinstance(side, dict) else set(side)
    return found


def test_no_product_or_product_type_is_in_two_offers():
    # Shopify gives each unit to one offer only, so an item in two offers would be charged in one of them.
    owner = {}
    for offer in catalog.OFFERS:
        for item in offer_items(offer):
            assert item not in owner, f"{item} is in {owner.get(item)} and {offer['id']}"
            owner[item] = offer["id"]
    whole_types = {side["type"] for o in catalog.OFFERS for side in (o["buy"], o["get"]) if isinstance(side, dict)}
    assert not whole_types & {p["type"] for p in catalog.products()}  # no named SKU is inside a whole type


def test_the_big_range_is_1000_products_the_same_every_time():
    first, again = catalog.big_range(), catalog.big_range()
    assert first == again
    assert len(first) == 1_000 and len({p["sku"] for p in first}) == 1_000
    assert {p["type"] for p in first} == set(catalog.BIG_TYPES.values())
    assert all(p["price_inr"] > 0 for p in first)
    assert not {p["sku"] for p in first} & PRODUCT_SKUS


def test_the_trimmed_range_is_exactly_the_first_1000_of_the_old_10000():
    # big_range.py --trim kept the products whose handles big_range(1000) gives, and deleted the rest.
    assert catalog.big_range(10_000)[:1_000] == catalog.big_range()


def test_the_big_range_has_sold_out_and_nearly_gone_items():
    stock = [p["stock"] for p in catalog.big_range()]
    assert 10 < stock.count(0) < 40
    assert 30 < sum(1 for s in stock if 0 < s <= 10) < 80


def data_offers(snippet):
    start = snippet.index('{"offers": ') + len('{"offers": ')
    return json.loads(snippet[start:snippet.index(',\n"cart"')])


def test_the_page_data_carries_every_offer_as_json():
    offers = data_offers(theme.data_snippet(IDS))
    assert [o["id"] for o in offers] == [o["id"] for o in catalog.OFFERS]
    for sent, offer in zip(offers, catalog.OFFERS):
        # A gift names its item; "buy N, get M free" gives the customer's cheapest item, so it names none.
        assert sent["get"] == (IDS[offer["get"][0]] if offer["kind"] == "gift" else None)
        if isinstance(offer["buy"], dict):
            assert sent["buy"] == {"type": offer["buy"]["type"]}  # a type, never thousands of ids
        else:
            assert sent["buy"] == {"ids": [IDS[s] for s in offer["buy"]]}


def test_the_page_data_lists_cart_lines_with_their_product_type_and_price():
    snippet = theme.data_snippet(IDS)
    assert "item.product.type | json" in snippet and "_bxgy_gift" in snippet
    assert '"original_price": {{ item.original_price }}' in snippet


def test_the_drawer_panel_reads_the_cart_once_for_all_25_offers():
    snippet = theme.progress_snippet(IDS, TITLES, COLLECTIONS)
    assert snippet.count("for item in cart.items") == 1
    for offer in catalog.OFFERS:
        assert snippet.count(offer["title"]) == 2  # its row, and the list of all offers


def fixed_add_buttons(snippet):
    """The variant ids written into Add buttons (not the ones Liquid fills in: add one more, suggestions)."""
    import re
    return {int(v) for v in re.findall(r'data-bxgy-add="(\d+)"', snippet)}


def test_half_price_offers_get_a_button_and_free_ones_do_not():
    snippet = theme.progress_snippet(IDS, TITLES, COLLECTIONS)
    half = [o for o in catalog.OFFERS if o["kind"] == "gift" and o["get_percent"] == 50]
    assert fixed_add_buttons(snippet) == {IDS[o["get"][0]] for o in half}  # a free gift is added by the script
    # a pair's second unit is the shopper's own size: "Add 1 more" of the line they have, never a fixed item


def test_every_offer_row_has_one_tap_to_add_one_more_of_what_the_shopper_has():
    snippet = theme.progress_snippet(IDS, TITLES, COLLECTIONS)
    for n in range(len(catalog.OFFERS)):
        assert f"assign v{n} = item.variant_id" in snippet
        assert f'data-bxgy-add="{{{{ v{n} }}}}"' in snippet


def test_the_drawer_suggests_up_to_3_products_that_each_earn_a_free_gift():
    snippet = theme.progress_snippet(IDS, TITLES, COLLECTIONS)
    assert snippet.count("all_products['") == len(theme.SUGGEST) <= 20  # Shopify allows 20 lookups a page
    assert f"bxgy_shown >= {theme.SUGGEST_SHOWN}" in snippet
    free_starters = {s for o in catalog.OFFERS if o["kind"] == "gift" and o["get_percent"] == 100
                     for s in catalog.skus(o["buy"])}
    for sku, _ in theme.SUGGEST:
        assert sku in free_starters
        assert f"bxgy_in_cart contains ',{catalog.handle(sku)},'" in snippet  # not suggested once it is in the cart


def test_the_drawer_lists_each_order_coupon_with_its_minimum_in_cents():
    snippet = theme.progress_snippet(IDS, TITLES, COLLECTIONS)
    for coupon in theme.order_coupons():
        assert f'data-bxgy-code="{coupon["code"]}"' in snippet
        assert f"cart.items_subtotal_price >= {coupon['minimum'] * 100}" in snippet
    assert "FREESHIP" in snippet and 'data-bxgy-code="FREESHIP"' not in snippet  # shipping is chosen at checkout


def test_the_page_data_names_the_order_coupons_for_the_script():
    snippet = theme.data_snippet(IDS)
    coupons = json.loads(snippet[snippet.index('"coupons": ') + len('"coupons": '):snippet.rindex("}")])
    assert coupons == ["SAVE5", "BREW10", "BREW15"]


def test_the_uploaded_script_has_the_core_inside_and_no_import_of_it():
    script = theme.cart_script()
    assert "export function createSyncer" in script
    assert "./bxgy-core.js" not in script.replace("// ---- bxgy-core.js ----", "").replace("// ---- end of bxgy-core.js ----", "")
    assert "import { CartLinesUpdateEvent, StandardEvents } from '@shopify/events';" in script


def test_free_rows_go_under_applied_and_the_rest_under_almost_there():
    snippet = theme.progress_snippet(IDS, TITLES, COLLECTIONS)
    assert snippet.count("assign bxgy_done = bxgy_done | append: row") == len(catalog.OFFERS)
    assert snippet.index("Applied to your cart") < snippet.index("Almost there") < snippet.index("Coupons")
    # free units of "buy N, get M free" count towards the set: total = own + free
    for n, o in enumerate(catalog.OFFERS):
        if o["kind"] == "same":
            assert f"assign total = b{n} | plus: t{n}" in snippet


def test_the_strip_counts_free_items_without_lookups():
    strip = theme.strip_snippet()
    assert "data-bxgy-strip" in strip and 'href="#bxgy-panel"' in strip
    assert "all_products" not in strip and strip.count("for item in cart.items") == 1


def test_apply_needs_no_request_to_know_the_codes_in_the_cart():
    assert 'data-bxgy-codes="{{ bxgy_codes | join: "," | escape }}"' in theme.coupon_rows()


def test_the_page_data_carries_the_offers_the_shopper_declined():
    assert '''"declined": {{ cart.attributes['_bxgy_declined'] | default: '' | split: ',' | json }}''' in theme.data_snippet(IDS)


def test_a_removed_free_item_can_be_added_back_from_the_panel():
    snippet = theme.progress_snippet(IDS, TITLES, COLLECTIONS)
    assert "assign bxgy_declined = cart.attributes['_bxgy_declined']" in snippet
    for offer in catalog.OFFERS:
        automatic = offer["get_percent"] == 100  # free items are added by the script, so they can be declined
        assert (f'data-bxgy-undecline="{offer["id"]}"' in snippet) == automatic
        # a pair adds nothing for the shopper, so there is nothing to decline
        assert (f"bxgy_declined contains ',{offer['id']},'" in snippet) == (offer["kind"] != "pair")


def test_every_offer_in_the_panel_links_to_where_to_buy_for_it():
    snippet = theme.progress_snippet(IDS, TITLES, COLLECTIONS)
    assert f'href="{look.OFFERS_PAGE}"' in snippet  # "See all 25 offers" at the top of the panel
    for offer in catalog.OFFERS:
        link = look.offer_link(offer, COLLECTIONS)
        assert snippet.count(f'href="{link}">{offer["title"]}</a>') == 2  # its row, and the list of all offers


def test_offer_links_go_to_the_product_or_the_product_type():
    press = next(o for o in catalog.OFFERS if o["id"] == "press-mug")
    lots = next(o for o in catalog.OFFERS if o["id"] == "lots-2-scoop")
    assert look.offer_link(press, COLLECTIONS) == "/products/gr-frp-350"
    assert look.offer_link(lots, COLLECTIONS) == "/collections/single-origin-lots"


def test_no_class_is_styled_in_two_generated_files():
    # Shopify puts every theme stylesheet on every page, so two files styling one class clash.
    import re
    files = {"progress": theme.progress_snippet(IDS, TITLES, COLLECTIONS), "strip": theme.strip_snippet(),
             "offers": look.offers_section(SHOP, COLLECTIONS, {}), "product": look.product_offers_block(SHOP, COLLECTIONS)}
    owners = {}
    for name, text in files.items():
        css = text[text.index("{% stylesheet %}"):text.index("{% endstylesheet %}")]
        for cls in set(re.findall(r"^ *[.]([a-z0-9_-]+)", css, re.M)):
            assert cls not in owners, f".{cls} is styled in {owners.get(cls)} and {name}"
            owners[cls] = name


def horizon_like():
    """The lines of Horizon's files that the patches anchor on."""
    return {
        "snippets/cart-drawer.liquid": ('<scroll-hint class="cart-drawer__items">\n'
                                        "  {% render 'cart-products', context: 'drawer' %}\n</scroll-hint>"),
        "snippets/cart-products.liquid": ("{%- if item.line_level_discount_allocations.size > 0 -%}\n"
                                          '<div class="cart-items__quantity-controls">\n'
                                          "                    {% render 'quantity-selector',\n"
                                          "                      can_update_quantity: can_update_quantity\n"
                                          "                    %}\n"
                                          '<button class="button cart-items__remove" type="button"\n'
                                          '  on:click="/onLineItemRemove/{{ item.index | plus: 1 }}">\n'
                                          """  <span class="visually-hidden">{{ 'accessibility.remove' | t }}</span>\n"""
                                          "</button>\n</div>\n"),
        "layout/theme.liquid": "<head>\n  </head>\n<body>\n</body>",
        # assets/product-form.js, the add-to-cart request and the cart read after it, as Horizon writes them
        "assets/product-form.js": ("    const fetchCfg = fetchConfig('javascript', { body: formData });\n\n"
                                   "    fetch(Theme.routes.cart_add_url, {\n"
                                   "      ...fetchCfg,\n"
                                   "      headers: {\n"
                                   "        ...fetchCfg.headers,\n"
                                   "        Accept: 'text/html',\n"
                                   "      },\n"
                                   "    })\n"
                                   "      .then((response) => response.json())\n"
                                   "      .then(async (response) => {\n"
                                   "          const cart = await this.#refreshCart()\n"
                                   "            .then((ajaxCart) => {\n"
                                   "          const cart = await this.#refreshCart();\n"),
    }


def test_the_patches_lock_free_items_label_them_and_load_the_script():
    out = {name: theme.patched(name, text) for name, text in horizon_like().items()}
    products = out["snippets/cart-products.liquid"]
    # Only the quantity control is locked on a free item, so its remove button still works.
    locked, selector = products.index('<div class="bxgy-locked" inert>'), products.index("render 'quantity-selector'")
    closed, remove = products.index("</div>{% endif %}"), products.index("cart-items__remove")
    assert locked < selector < closed < remove
    assert "can_remove" not in products
    assert "Free with your order" in products
    drawer = out["snippets/cart-drawer.liquid"]
    # the shopper's products first: strip, then the lines, then the panel, all inside the scrolling list
    assert drawer.index("render 'bxgy-strip'") < drawer.index("render 'cart-products'") < drawer.index("render 'bxgy-progress'")
    assert drawer.index("render 'bxgy-progress'") < drawer.index("</scroll-hint>")
    assert drawer.index("render 'bxgy-cart-json'") < drawer.index("</scroll-hint>")  # inside the drawer section
    assert "bxgy-cart.js" in out["layout/theme.liquid"] and "render 'bxgy-data'" in out["layout/theme.liquid"]


def test_the_product_form_asks_our_script_first_and_keeps_horizons_own_request_and_read_as_the_fallback():
    form = theme.patched("assets/product-form.js", horizon_like()["assets/product-form.js"])
    assert "(window.bxgyAdd?.(formData) ||\n      fetch(Theme.routes.cart_add_url, {" in form
    assert "}).then((response) => response.json()))\n      .then(async (response) => {" in form
    assert "await (window.bxgyCartFrom?.(response) || this.#refreshCart())" in form
    assert form.count("this.#refreshCart()") == 2  # the fallback, and the other read Horizon makes, untouched
    assert form.count("fetch(Theme.routes.cart_add_url") == 1


def test_the_drawer_carries_the_cart_in_the_form_the_script_reads():
    snippet = theme.cart_json_snippet()
    core = (Path(theme.__file__).parent / "theme" / "assets" / "bxgy-core.js").read_text(encoding="utf-8")
    start = """const CART_START = '<script type="application/json" data-bxgy-cart>';"""
    assert start in core and '<script type="application/json" data-bxgy-cart>' in snippet
    for field in ['"currency": {{ cart.currency.iso_code | json }}', '"item_count": {{ cart.item_count }}',
                  '"total_price": {{ cart.total_price }}', '"key": {{ item.key | json }}', '"variant_id": {{ item.variant_id }}',
                  '"quantity": {{ item.quantity }}', '"final_line_price": {{ item.final_line_price }}',
                  '"product_type": {{ item.product.type | json }}', '"original_price": {{ item.original_price }}',
                  """"_bxgy_gift": {{ item.properties['_bxgy_gift'] | json }}"""]:
        assert field in snippet, field
    assert snippet.count("for item in cart.items") == 1


def test_a_product_page_tells_the_script_its_type_and_prices():
    snippet = theme.data_snippet(IDS)
    assert '"product": {%- if template.name == "product" and product -%}' in snippet
    assert '"type": {{ product.type | json }}' in snippet and '"{{ v.id }}": {"price": {{ v.price }}' in snippet
    assert "{%- else -%}null{%- endif -%}" in snippet  # every other page: null


def test_a_product_page_gives_what_the_drawer_needs_to_draw_its_line_at_once():
    product = theme.PAGE_PRODUCT
    for field in ['"title": {{ product.title | json }}', '"compare": {{ v.compare_at_price | default: "null" }}',
                  '"url": {{ v.url | json }}', "{{ bxgy_pic | image_url: width: 250 | json }}",  # the cart line's picture size
                  "{%- unless product.has_only_default_variant -%}", "[{{ product.options[forloop.index0] | json }}, {{ value | json }}]"]:
        assert field in product, field
    assert "v.image | default: product.featured_image" in product  # the variant's picture, as the cart line uses


def test_the_instant_data_is_drawn_only_in_the_shops_own_currency():
    snippet = theme.data_snippet(IDS, {"7": {"title": "Mug", "handle": "mug", "image": None, "price": 399, "compare": None, "options": []}})
    instant = snippet[snippet.index('"instant": '):snippet.index('"coupons"')]
    assert instant.startswith('"instant": {%- if cart.currency.iso_code == shop.currency -%}')
    assert instant.rstrip().endswith("{%- else -%}null{%- endif -%},")  # another currency: the drawer waits for Shopify
    assert '"products": {"7": {"compare": null, "handle": "mug", "image": null, "options": [], "price": 399, "title": "Mug"}}' in instant
    for key, translation in theme.INSTANT_LABELS.items():
        assert f'"{key}": {{{{ \'{translation}\' | t | json }}}}' in instant  # the shop's own words, its language
    for key, icon in theme.INSTANT_ICONS.items():
        assert f'"{key}": {{{{ \'{icon}\' | inline_asset_content | json }}}}' in instant  # Horizon's own icons
    # The formats Horizon's cart uses: lines and total each follow their "show currency code" setting.
    assert "settings.currency_code_enabled_cart_items" in instant and "settings.currency_code_enabled_cart_total" in instant
    assert "{% render 'tax-info', has_discounts_enabled: settings.show_add_discount_code %}" in instant


def test_offers_carry_shopifys_name_for_them_which_the_cart_line_lists():
    assert [o["title"] for o in data_offers(theme.data_snippet(IDS))] == [o["title"] for o in catalog.OFFERS]


def test_the_items_drawn_at_once_cover_every_free_half_price_and_suggested_item():
    skus = set(theme.instant_skus())
    for offer in catalog.OFFERS:
        if offer["kind"] == "gift":
            assert set(offer["get"]) <= skus, offer["id"]
        if offer["kind"] == "pair":
            assert set(offer["buy"]) <= skus, offer["id"]  # the jars: their price per unit changes with a pair
    assert {sku for sku, _ in theme.SUGGEST} <= skus
    assert len(skus) < 40  # every page carries them: kept short


def test_product_pictures_come_from_the_stores_own_address_at_the_cart_lines_size():
    url = "https://cdn.shopify.com/s/files/1/0985/1234/5678/files/ac-mug-350.png?v=1796381752"
    assert theme.storefront_image(url) == "/cdn/shop/files/ac-mug-350.png?v=1796381752&width=250"
    assert theme.storefront_image("https://example.com/a.png") == "https://example.com/a.png?width=250"
    assert theme.storefront_image(None) is None
    assert theme.cents("13.99") == 1399 and theme.cents("0.29") == 29 and theme.cents(None) is None


def test_the_drawer_hides_its_empty_message_while_drawn_lines_show_and_mutes_horizons_second_animation():
    css = theme.progress_snippet(IDS, TITLES, COLLECTIONS)
    assert ".cart-drawer__inner.bxgy-instant-open > cart-items-component { display: none; }" in css
    assert ".bxgy-settling .cart-items__table-row.adding { animation: none; }" in css
    assert ".bxgy-instant-line .quantity-selector" in css and "pointer-events: none" in css


def test_pages_load_on_hover_but_never_the_cart_checkout_account_or_a_discount_link():
    import json as json_module
    head = theme.patched("layout/theme.liquid", horizon_like()["layout/theme.liquid"])
    rules = head[head.index('<script type="speculationrules">') + len('<script type="speculationrules">'):head.index("</script>")]
    rule = json_module.loads(rules)["prefetch"][0]
    assert rule["eagerness"] == "moderate"  # on hover, not every link on the page
    never = rule["where"]["and"][1]["not"]["href_matches"]
    for path in ["/cart*", "/checkout*", "/account*", "/password*", "/discount/*", "/*/cart*", "/*/discount/*"]:
        assert path in never
    assert head.index("speculationrules") < head.index("</head>")


def test_a_free_item_has_a_remove_that_declines_it_and_every_line_says_remove():
    products = theme.patched("snippets/cart-products.liquid", horizon_like()["snippets/cart-products.liquid"])
    # free line: our remove (the script declines the offer); any other line: Horizon's own remove
    assert theme.DECLINE == '''data-bxgy-decline="{{ item.properties['_bxgy_gift'] | escape }}" data-bxgy-key="{{ item.key }}"'''
    assert ("{% if item.properties['_bxgy_gift'] != blank %}" + theme.DECLINE
            + '{% else %}on:click="/onLineItemRemove/{{ item.index | plus: 1 }}"{% endif %}') in products
    assert """<span class="bxgy-remove-text">{{ 'accessibility.remove' | t }}</span>""" in products
    assert "visually-hidden" not in products


def test_the_patches_stop_if_horizon_changed():
    with pytest.raises(SystemExit):
        theme.patched("layout/theme.liquid", "<body></body></body>")  # the anchor twice
    with pytest.raises(SystemExit):
        theme.patched("snippets/cart-drawer.liquid", "no anchor here")


def test_the_patches_stop_if_the_original_was_already_edited():
    with pytest.raises(SystemExit):
        theme.patched("layout/theme.liquid", "{% render 'bxgy-data' %}</body>")


# --- the store's look (look.py): offline, with stand-ins for Horizon's JSON and the store's products --------
import look  # noqa: E402

SHOP = {p["sku"]: {"handle": catalog.handle(p["sku"]), "title": p["title"], "image": f"https://cdn.example/{p['sku']}.png",
                   "variant": IDS[p["sku"]]} for p in catalog.products()}
COLLECTIONS = {title: title.lower().replace(" ", "-") for title in GROUP_TYPES}


def horizon_index():
    text_block = {"type": "text", "settings": {"text": "<p>Browse our latest products</p>", "type_preset": "h2"}, "blocks": {}}
    button = {"type": "button", "settings": {"label": "Shop all", "link": "shopify://collections/all", "style_class": "button-custom"}, "blocks": {}}
    product_list = {"type": "product-list", "settings": {"collection": "all", "max_products": 8}, "blocks": {"static-header": {
        "type": "_product-list-content", "blocks": {"t": {"type": "_product-list-text", "settings": {"text": "<h3>x</h3>"}}}}}}
    return {"sections": {"hero_1": {"type": "hero", "blocks": {"text_1": text_block, "button_1": button},
                                    "block_order": ["text_1", "button_1"], "settings": {}},
                         "list_1": product_list}, "order": ["hero_1", "list_1"]}


def test_the_home_page_shows_the_offers_right_under_the_banner():
    index = look.home(horizon_index(), "shopify://shop_images/daily-brew-hero.png")
    assert index["order"][:2] == ["hero_1", "bxgy_offers"]
    assert index["sections"]["bxgy_offers"]["type"] == "bxgy-offers"
    hero = index["sections"]["hero_1"]
    assert hero["settings"]["image_1"] == "shopify://shop_images/daily-brew-hero.png"
    assert hero["block_order"] == ["text_1", "bxgy_lead", "bxgy_offers_button", "button_1"]
    assert hero["blocks"]["bxgy_offers_button"]["settings"]["link"] == "/#offers"
    rows = [index["sections"][k] for k in index["order"][2:]]
    assert rows and all(r["type"] == "product-list" for r in rows)
    assert horizon_index()["sections"]["list_1"]["settings"]["collection"] == "all"  # the original is not changed


def test_the_home_offers_section_has_a_card_for_every_offer_and_every_coupon():
    section = look.offers_section(SHOP, COLLECTIONS, {p: f"https://cdn.example/range-{p}.png" for p in look.BIG_PREFIX})
    for offer in catalog.OFFERS:
        assert offer["title"] in section
    for coupon in catalog.COUPONS:
        assert f"<code>{coupon['code']}</code>" in section
    assert 'id="offers"' in section and '{% schema %}' in section
    assert section.count('loading="lazy"') == len(catalog.OFFERS)  # pictures below the banner load when seen


def test_a_product_page_lists_the_offers_it_is_part_of_without_lookups():
    block = look.product_offers_block(SHOP, COLLECTIONS)
    assert "all_products" not in block and "for " not in block
    assert "block.shopify_attributes" in block
    for offer in catalog.OFFERS:
        assert offer["title"] in block


def test_the_product_page_puts_the_offers_right_under_the_buy_buttons_once():
    details = {"type": "_product-details", "block_order": ["title", "buy", "text"],
               "blocks": {"title": {"type": "group"}, "buy": {"type": "buy-buttons"}, "text": {"type": "text"}}}
    product = {"sections": {"main": {"type": "product-information", "blocks": {"product-details": details}},
                            "rec": {"type": "product-recommendations"}}, "order": ["main", "rec"]}
    once = look.product_page(product)
    order = once["sections"]["main"]["blocks"]["product-details"]["block_order"]
    assert order == ["title", "buy", "bxgy_product_offers", "text"]
    again = look.product_page(once)["sections"]["main"]["blocks"]["product-details"]["block_order"]
    assert again == order and once["order"] == ["main", "rec"]


def test_the_announcement_bar_names_the_offers_and_a_coupon():
    header = {"sections": {"bar": {"type": "header-announcements", "block_order": ["a"],
                                   "blocks": {"a": {"type": "_announcement", "settings": {"text": "Welcome"}}}}}}
    bar = look.announcements(header)["sections"]["bar"]
    texts = [bar["blocks"][k]["settings"]["text"] for k in bar["block_order"]]
    assert "25 offers" in texts[0] and "BREW10" in texts[1]


def test_the_announcements_link_to_the_offers_page():
    header = {"sections": {"bar": {"type": "header-announcements", "block_order": ["a"],
                                   "blocks": {"a": {"type": "_announcement", "settings": {"text": "Welcome"}}}}}}
    bar = look.announcements(header)["sections"]["bar"]
    links = [bar["blocks"][k]["settings"]["link"] for k in bar["block_order"]]
    assert links == [look.OFFERS_PAGE, f"{look.OFFERS_PAGE}#bxgy-coupons"]


def test_the_offers_section_has_jump_links_to_each_kind_and_see_all_links():
    section = look.offers_section(SHOP, COLLECTIONS, {})
    for anchor, name, _, offers in look.offer_groups():
        assert f'id="{anchor}"' in section and f'<a href="#{anchor}">{name} <span>{len(offers)}</span></a>' in section
        if len(offers) > look.PREVIEW:  # the home page shows the first few; "See all" goes to that kind on the Offers page
            assert f'href="{look.OFFERS_PAGE}#{anchor}">See all {len(offers)} &rarr;</a>' in section
    assert 'id="bxgy-coupons"' in section and '<a href="#bxgy-coupons">' in section
    hidden = sum(max(0, len(offers) - look.PREVIEW) for _, _, _, offers in look.offer_groups())
    assert section.count("bxgy-card--more") == hidden + 1  # the cards, and the one CSS rule that hides them
    schema = json.loads(section[section.index("{% schema %}") + 12:section.index("{% endschema %}")])
    layout = next(s for s in schema["settings"] if s["id"] == "layout")
    assert {o["value"] for o in layout["options"]} == {"preview", "all"} and layout["default"] == "preview"
    assert 'class="bxgy-home page-width{% if section.settings.layout == "all" %} bxgy-home--all{% endif %}"' in section


def test_a_card_link_never_leaves_its_arrow_alone_on_a_line():
    # A long product name wrapped and left "→" by itself on the next line (seen on the Araku card).
    section = look.offers_section(SHOP, COLLECTIONS, {})
    assert section.count('&nbsp;&rarr;</span>') == len(catalog.OFFERS) and ' &rarr;</span>' not in section
    block = look.product_offers_block(SHOP, COLLECTIONS)
    assert ' &rarr;</a></li>' not in block


def test_the_home_page_shows_a_preview_and_the_offers_page_shows_every_offer():
    index = look.home(horizon_index(), "shopify://shop_images/daily-brew-hero.png")
    assert index["sections"]["bxgy_offers"]["settings"]["layout"] == "preview"
    collection = {"sections": {"section": {"type": "section", "settings": {}}, "main": {"type": "main-collection", "settings": {}}},
                  "order": ["section", "main"]}
    page = look.offers_page(collection)
    assert page["order"] == ["section", "bxgy_offers", "main"]
    assert page["sections"]["bxgy_offers"] == {"type": "bxgy-offers", "settings": {"layout": "all"}}


def test_the_offers_page_is_a_collection_in_the_menu_shown_with_its_own_template():
    import seed
    assert f"/collections/{seed.OFFERS_COLLECTION['handle']}" == look.OFFERS_PAGE
    assert seed.OFFERS_COLLECTION["templateSuffix"] == "offers"  # templates/collection.offers.json (look.files)
    rule = seed.OFFERS_COLLECTION["ruleSet"]["rules"][0]
    assert rule == {"column": "TAG", "relation": "EQUALS", "condition": seed.OFFER_TAG}


def test_a_free_items_own_page_links_to_what_earns_it():
    block = look.product_offers_block(SHOP, COLLECTIONS)
    assert f'<a href="/products/gr-frp-350">Buy a French Press, get a Daily Brew mug free&nbsp;&rarr;</a>' in block
    assert f'href="{look.OFFERS_PAGE}">See all 25 offers</a>' in block


def test_the_colours_and_heading_font_are_set_from_a_preset_name_too():
    data = {"current": "Default", "presets": {"Default": {"color_palette": {"background": "#ffffff"}, "type_heading_font": "inter_n7"}}}
    current = look.settings(data)["current"]
    assert current["color_palette"] == look.PALETTE and current["type_heading_font"] == look.HEADING_FONT
    assert data["presets"]["Default"]["type_heading_font"] == "inter_n7"


def test_the_cart_drawer_opens_by_itself_when_a_product_is_added():
    current = look.settings({"current": {"cart_type": "drawer"}})["current"]
    assert current["auto_open_cart_drawer"] is True and current["cart_type"] == "drawer"
    assert current["add_to_cart_animation"] is True  # the picture flies into the cart, also from the drawer
    assert '"fly": {{ settings.add_to_cart_animation | json }},' in theme.data_snippet(IDS)
    css = theme.progress_snippet(IDS, TITLES, COLLECTIONS)
    for rule in (".bxgy-suggest__item--adding", ".cart-items__table-row.bxgy-just-added", ".bxgy-bump",
                 "prefers-reduced-motion"):  # a drawer Add: pulse, the new lines drop in, the heading bounces
        assert rule in css
    assert ".bxgy-adding .cart-drawer--empty .theme-drawer__title" in css  # "Adding to your cart" while it fills


def test_theme_json_files_parse_with_shopify_comment_on_top():
    assert look.parse('/* generated */\n{"a": 1}') == {"a": 1}
    assert look.parse('{"a": 1}') == {"a": 1}


def test_the_readme_results_name_the_coupon_checks(monkeypatch):
    import report
    checks = {"checks": 2, "passed": 2, "seconds": 1, "results": [
        {"check": "drawer cart 1: fine", "ok": True, "free_lines": 1, "free_items_worth": 4.99},
        {"check": "coupon SAVE5 on 4 concentrates: refused, as the drawer says", "ok": True}]}
    monkeypatch.setattr(report, "load", lambda name: checks if name == "offers_check.json" else None)
    block = report.results_block()
    assert "**2 of 2**" in block and "1 more check coupon minimums" in block


def test_the_coffee_jar_comes_in_three_sizes_and_each_size_pairs_only_with_itself():
    sizes = [p for p in catalog.products() if p.get("product") == catalog.SIZED["handle"]]
    assert [(p["sku"], p["size"], p["price_usd"]) for p in sizes] == [("CJ-100", "100 g", 2.0), ("CJ-200", "200 g", 3.5),
                                                                      ("CJ-500", "500 g", 8.0)]
    assert {catalog.handle(p["sku"]) for p in sizes} == {"daily-brew-coffee-jar"}  # one product, three variants
    pairs = [o for o in catalog.OFFERS if o["kind"] == "pair"]
    assert [(o["buy"], o["get"], o["buy_qty"], o["get_qty"], o["get_percent"]) for o in pairs] == [
        ([s], [s], 1, 1, 50) for s in ("CJ-100", "CJ-200", "CJ-500")]  # $2 + $2 = $3: the second at half price
    assert all(o["limit"] is None for o in pairs)  # 4 jars: 2 at half price
    assert len(catalog.OFFERS) == 25  # Shopify's limit: three near-duplicates made room


def test_the_sized_product_is_one_product_with_a_size_option(monkeypatch):
    import seed
    product = seed.sized_input("USD", "gid://shopify/Location/1")
    assert product["handle"] == "daily-brew-coffee-jar" and seed.OFFER_TAG in product["tags"]
    assert product["productOptions"] == [{"name": "Size", "values": [{"name": "100 g"}, {"name": "200 g"}, {"name": "500 g"}]}]
    assert [(v["sku"], v["price"]) for v in product["variants"]] == [("CJ-100", "2.00"), ("CJ-200", "3.50"), ("CJ-500", "8.00")]


def test_a_pair_row_counts_pairs_and_offers_one_more_of_the_same_size():
    snippet = theme.progress_snippet(IDS, TITLES, COLLECTIONS)
    n = next(i for i, o in enumerate(catalog.OFFERS) if o["id"] == "jar-100-pair")
    assert f"assign pairs = b{n} | divided_by: 2" in snippet and f"assign rest = b{n} | modulo: 2" in snippet
    assert f"'{theme.ids_csv(['CJ-100'], IDS)}' contains key" in snippet  # counts only the 100 g variant
    assert f'data-bxgy-add="{{{{ v{n} }}}}">Add 1 more</button>' in snippet
    data = json.loads(theme.data_snippet(IDS).split("\n")[2][len('{"offers": '):-1])
    assert all(o["get"] is None for o in data if o["kind"] == "pair")  # the script never adds a pair's unit


def test_the_pairs_are_the_first_offers_on_the_home_and_offers_pages():
    anchor, name, _, offers = look.offer_groups()[0]
    assert (anchor, name) == ("bxgy-pairs", "Second one half price") and len(offers) == 3
    section = look.offers_section(SHOP, COLLECTIONS, {})
    assert section.index('id="bxgy-pairs"') < section.index('id="bxgy-free-gifts"')
    assert "2nd one half price" in section and "Daily Brew Coffee Jar (100 g)" in section


def test_no_generated_liquid_opens_an_output_tag_by_accident():
    # "{" right before "{%" reads as "{{%", an output tag Shopify refuses ("not properly terminated").
    generated = [theme.data_snippet(IDS), theme.progress_snippet(IDS, TITLES, COLLECTIONS), theme.strip_snippet(),
                 theme.cart_json_snippet(), theme.PREFETCH,
                 look.offers_section(SHOP, COLLECTIONS, {}), look.product_offers_block(SHOP, COLLECTIONS)]
    assert not any("{{%" in text for text in generated)
