"""Random carts on the demo shop: rules that must hold for every cart, not just the examples."""
import random

import pytest

from shop.pricing import COD_FEE, FREE_SHIPPING_ABOVE, SHIPPING, product_units
from shop.deals import plan
from tests.test_deals import oracle

CODES = [None, None, "BREW15", "FLAT100", "BUNDLE10", "BEANS20", "LAUNCH50", "DIWALI10", "SOON25", "NOSUCH"]


def random_cart(rng, skus, packs):
    lines = [{"sku": rng.choice(skus), "qty": rng.randint(1, 4)} for _ in range(rng.randint(1, 6))]
    if rng.random() < 0.3:
        lines.append({"sku": rng.choice(packs), "qty": 1})
    return lines


@pytest.fixture
def shop(app):
    conn = app.db.conn()
    skus = [r[0] for r in conn.execute("SELECT sku FROM products WHERE featured = 1 AND stock > 0")]
    packs = [r[0] for r in conn.execute("SELECT sku FROM bundles WHERE active = 1 AND rule IS NOT 'VALUE'")]
    return app, skus, packs


def test_every_total_adds_up_on_500_random_carts(shop):
    app, skus, packs = shop
    rng = random.Random(11)
    for _ in range(500):
        lines, code, payment = random_cart(rng, skus, packs), rng.choice(CODES), rng.choice(["prepaid", "prepaid", "cod"])
        q, _ = app.orders.price(lines, code, None, payment)
        assert q.total == q.subtotal - q.offer_discount - q.coupon_discount + q.shipping + q.cod_fee
        assert sum(l.total for l in q.lines) == q.goods
        assert all(0 <= l.offer + l.coupon <= l.base and l.dealt <= l.qty for l in q.lines)
        assert q.shipping == (0 if q.goods > FREE_SHIPPING_ABOVE else SHIPPING)
        assert q.cod_fee == (COD_FEE if payment == "cod" else 0)
        assert (q.coupon_discount > 0) <= (q.coupon_code == (code or "").upper())


def test_a_coupon_never_makes_the_total_higher(shop):
    app, skus, packs = shop
    rng = random.Random(12)
    for _ in range(400):
        lines, code = random_cart(rng, skus, packs), rng.choice(CODES[2:])
        with_code, _ = app.orders.price(lines, code)
        without, _ = app.orders.price(lines)
        assert with_code.total <= without.total, (lines, code)


def test_line_order_and_split_lines_do_not_change_the_price(shop):
    app, skus, packs = shop
    rng = random.Random(13)
    for _ in range(200):
        lines, code = random_cart(rng, skus, packs), rng.choice(CODES)
        shuffled = rng.sample(lines, len(lines))
        split = [{"sku": l["sku"], "qty": 1} for l in lines for _ in range(l["qty"])]
        totals = {app.orders.price(x, code)[0].total for x in (lines, shuffled, split)}
        assert len(totals) == 1


def test_offers_are_the_best_possible_on_random_small_carts(shop):
    """The real catalog's offers and packages, against trying every assignment of every unit."""
    app, skus, _ = shop
    rng = random.Random(14)
    now = app.orders.clock()
    for _ in range(150):
        lines = [{"sku": rng.choice(skus), "qty": rng.randint(1, 3)} for _ in range(rng.randint(1, 4))]
        merged = {}
        for l in lines:
            merged[l["sku"]] = merged.get(l["sku"], 0) + l["qty"]
        if sum(merged.values()) > 8:
            continue
        items = app.catalog.items(list(merged))
        packages, _ = app.catalog.package_offers(list(merged))
        offers = [o for o in app.catalog.offers() if o.live(now)] + packages
        units = {s: (n, items[s].price, items[s].category) for s, n in merged.items()}
        q, _ = app.orders.price(lines)
        assert q.offer_discount == oracle(units, offers), lines
        assert q.offer_discount == sum(u.saving for u in plan(product_units(q.lines), offers)[0])
