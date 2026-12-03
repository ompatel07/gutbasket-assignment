"""Fills an empty database with the demo shop: Daily Brew's range (the prices in the knowledge base plus
sample items for a fuller shop), hand-made and rule-made packages, automatic offers with dates, and
coupons, plus generated SKUs up to any catalog size to prove speed at scale. Deterministic apart from
the offer dates, which are set relative to today so the demo's offers are always running.

    python -m shop.seed data/cart.db 100000
"""
import random
import sys
from datetime import datetime, timedelta, timezone

from shop import packages
from shop.db import Database
from shop.packages import package_price

# The shop's own range: (sku, name, category, price, mrp, stock, description). Featured, shown first.
# kb-012/013/014/016 give the real items and prices; the rest are samples for a fuller demo shop.
KB, SAMPLE = "From the Daily Brew knowledge base.", "Sample item for the demo shop."
RANGE = [
    ("CB-CLS-6", "Classic Cold Brew (6 × 200 ml)", "cold-brew", 54_000, 60_000, 5_000,
     "Only arabica coffee and water, with no added sugar, milk or preservatives. Vegan. Keep refrigerated at 2–6°C. " + KB),
    ("CB-HZL-6", "Hazelnut Cold Brew (6 × 200 ml)", "cold-brew", 60_000, 66_000, 5_000,
     "Natural hazelnut flavour and 4 g cane sugar per bottle. Packed in a facility that handles tree nuts. " + KB),
    ("CB-VAN-6", "Vanilla Cold Brew (6 × 200 ml)", "cold-brew", 60_000, 66_000, 5_000,
     "Cold brew with natural vanilla flavour, lightly sweetened. Keep refrigerated. " + SAMPLE),
    ("CB-MOC-6", "Mocha Cold Brew (6 × 200 ml)", "cold-brew", 62_000, 68_000, 5_000,
     "Cold brew with cocoa, lightly sweetened. Keep refrigerated. " + SAMPLE),
    ("CB-OAT-6", "Oat Milk Cold Brew Latte (6 × 200 ml)", "cold-brew", 66_000, 72_000, 5_000,
     "Cold brew with oat milk, dairy-free. Keep refrigerated. " + SAMPLE),
    ("BN-MED-250", "Medium Roast Beans (250 g)", "beans", 39_900, 39_900, 5_000,
     "100% arabica from Chikmagalur, Karnataka, with chocolate and orange notes. " + KB),
    ("BN-DRK-250", "Dark Roast Beans (250 g)", "beans", 39_900, 39_900, 5_000,
     "70% arabica and 30% robusta from Chikmagalur: stronger, and better with milk. " + KB),
    ("BN-DCF-250", "Decaf Beans (250 g)", "beans", 39_900, 39_900, 5_000,
     "Medium roast arabica with most of the caffeine removed. " + SAMPLE),
    ("BN-ESP-250", "Espresso Roast Beans (250 g)", "beans", 42_900, 42_900, 5_000,
     "A darker roast for espresso and moka pots. " + SAMPLE),
    ("BN-COO-250", "Coorg Single Origin Beans (250 g)", "beans", 49_900, 49_900, 5_000,
     "Medium-dark, with spice and cocoa notes. " + SAMPLE),
    ("BN-ARK-250", "Araku Single Origin Beans (250 g)", "beans", 54_900, 54_900, 5_000,
     "Light-medium, fruity and floral. " + SAMPLE),
    ("BN-MED-1K", "Medium Roast Beans (1 kg)", "beans", 1_39_900, 1_59_600, 5_000,
     "The Medium Roast in a 1 kg bag, cheaper than four 250 g bags. " + SAMPLE),
    ("IN-100", "Instant Coffee (100 g jar)", "instant", 24_900, 24_900, 5_000,
     "A 100 g jar. Buy 2 get 1 free on 100 g jars. " + KB),
    ("IN-HZL-100", "Hazelnut Instant Coffee (100 g jar)", "instant", 27_900, 27_900, 5_000,
     "Instant coffee with hazelnut flavour. Part of buy 2 get 1 free on 100 g jars. " + SAMPLE),
    ("IN-DCF-100", "Decaf Instant Coffee (100 g jar)", "instant", 26_900, 26_900, 5_000,
     "Decaf instant coffee. Part of buy 2 get 1 free on 100 g jars. " + SAMPLE),
    ("IN-STK-10", "Instant Coffee Sticks (box of 10)", "instant", 9_900, 9_900, 5_000,
     "Single-serve sticks for travel. Not a 100 g jar, so not part of the jar offer. " + SAMPLE),
    ("GR-FRP-350", "French Press (350 ml)", "brewers", 1_19_900, 1_49_900, 5_000,
     "Borosilicate glass and steel. Makes two mugs. " + SAMPLE),
    ("GR-POUR-02", "Pour-Over Dripper (size 02)", "brewers", 89_900, 99_900, 5_000,
     "Ceramic dripper for one or two cups. " + SAMPLE),
    ("GR-MOKA-3", "Moka Pot (3 cups)", "brewers", 1_49_900, 1_79_900, 5_000,
     "Aluminium stovetop pot for strong coffee. " + SAMPLE),
    ("GR-CBJ-1L", "Cold Brew Jar (1 litre)", "brewers", 99_900, 1_19_900, 5_000,
     "Glass jar with a fine steel filter for cold brew at home. " + SAMPLE),
    ("AC-GRND-01", "Hand Grinder (ceramic burr)", "accessories", 1_89_900, 2_29_900, 6,
     "Adjustable from espresso to French press. Only a few left. " + SAMPLE),
    ("AC-MUG-350", "Daily Brew Mug (350 ml)", "accessories", 34_900, 34_900, 5_000,
     "Stoneware mug. " + SAMPLE),
    ("AC-TMB-500", "Steel Tumbler (500 ml)", "accessories", 79_900, 89_900, 5_000,
     "Keeps cold brew cold for 12 hours. " + SAMPLE),
    ("AC-FLT-100", "Paper Filters (pack of 100)", "accessories", 19_900, 19_900, 5_000,
     "For size 02 drippers. " + SAMPLE),
    ("AC-SCL-01", "Coffee Scale with Timer", "accessories", 1_29_900, 1_49_900, 0,
     "Weighs to 0.1 g. Out of stock, to show how the shop handles it. " + SAMPLE),
]
CATEGORIES = {"cold-brew": "Cold brew", "beans": "Coffee beans", "instant": "Instant coffee", "brewers": "Brewers",
              "accessories": "Accessories"}

# Packages made by hand (the rule-made ones come from shop/packages.py).
HAND_MADE = [
    ("PK-STARTER", "Starter Kit", 99_900, [("BN-MED-250", 1), ("CB-CLS-6", 1), ("IN-100", 1)],
     "One of everything we make: Medium Roast beans, an instant coffee jar and a Classic 6-pack."),
    ("PK-CB-12", "Party Pack: 2 × Classic Cold Brew", 99_900, [("CB-CLS-6", 2)], "Two Classic 6-packs: 12 bottles."),
    ("PK-DUO", "Cold Brew Duo", 1_05_000, [("CB-CLS-6", 1), ("CB-HZL-6", 1)], "One Classic and one Hazelnut 6-pack."),
]

# Automatic offers. Dates are days from today: (start, end), None = open. kb-016 is the jar offer.
OFFERS = [
    # id, label, kind, buy, get, size, price, basis points, category, days
    ("B2G1-INSTANT", "Buy 2 get 1 free on 100 g instant jars", "bxgy", 2, 1, 0, 0, 0, None, (-30, None)),
    ("CB-ANY3", "Any 3 cold brew 6-packs for ₹1,499", "mix", 0, 0, 3, 1_49_900, 0, None, (-3, 45)),
    ("BEANS-FEST", "Beans Fest: 10% off all coffee beans", "percent", 0, 0, 0, 0, 1000, "beans", (-2, 30)),
    ("GEAR-FEST", "Gear Fest: 15% off brewers", "percent", 0, 0, 0, 0, 1500, "brewers", (5, 20)),
    ("MONSOON", "Monsoon Sale: 20% off accessories", "percent", 0, 0, 0, 0, 2000, "accessories", (-60, -30)),
]

# code, kind, value, max_discount, order_above, applies_kind, applies_value, combinable, starts, ends, max_uses, per_customer
# Start and end are ISO dates, or days from today for the demo's relative ones.
COUPONS = [
    ("BREW15", "percent", 1500, None, 49_900, "all", "", 0, None, None, None, 1),       # kb-015
    ("FLAT100", "flat", 10_000, None, 99_900, "all", "", 1, None, None, None, None),
    ("BUNDLE10", "percent", 1000, 30_000, 0, "bundles", "", 1, None, None, None, None),
    ("BEANS20", "percent", 2000, 50_000, 0, "category", "beans", 0, None, None, 5000, None),
    ("LAUNCH50", "flat", 5_000, None, 0, "all", "", 0, None, None, 100, 1),
    ("DIWALI10", "percent", 1000, 20_000, 0, "all", "", 0, "2025-10-01T00:00:00Z", "2025-11-15T23:59:59Z", None, None),
    ("SOON25", "percent", 2500, 50_000, 0, "all", "", 0, 10, 40, None, None),
    ("FIRST10", "flat", 20_000, None, 0, "all", "", 0, None, None, 10, 1),
]
USED_UP = {"FIRST10": 10}  # already used by its first 10 customers

ORIGINS = "Chikmagalur Coorg Araku Wayanad Nilgiris Bababudangiri Yercaud Shevaroy Pulney Biligiri".split()
ROASTS = "Light Medium Dark Espresso French Vienna".split()
FLAVOURS = "Classic Hazelnut Vanilla Caramel Mocha Cinnamon Coconut Orange Almond Cardamom".split()
BREWERS = "French-Press Pour-Over-Dripper Moka-Pot Kettle Cold-Brew-Jar".split()
ACCESSORIES = "Grinder Tumbler Mug Scale Filter-Papers".split()
COLOURS = "Black White Steel Copper Green Blue Red Sand".split()
SIZES = (("250 g", 1), ("500 g", 2), ("1 kg", 4))


def iso(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def when(value, now):
    """An ISO date as is, a number of days from today, or None."""
    if value is None or isinstance(value, str):
        return value
    return iso(now + timedelta(days=value))


def generated_product(i, rng):
    kind = rng.choice(("beans", "beans", "cold-brew", "instant", "brewers", "accessories"))
    if kind == "beans":
        size, mult = rng.choice(SIZES)
        name, price = f"{rng.choice(ORIGINS)} {rng.choice(ROASTS)} Roast Beans {size} lot {i}", 34_900 * mult
    elif kind == "cold-brew":
        pack = rng.choice((6, 12, 24))
        name, price = f"{rng.choice(FLAVOURS)} Cold Brew 200 ml x {pack} batch {i}", 9_000 * pack
    elif kind == "instant":
        name, price = f"{rng.choice(FLAVOURS)} Instant Coffee 100 g jar {i}", rng.choice((19_900, 24_900, 29_900))
    else:
        names = BREWERS if kind == "brewers" else ACCESSORIES
        name, price = f"{rng.choice(names).replace('-', ' ')} {rng.choice(COLOURS)} model {i}", rng.randrange(29_900, 4_99_900, 100)
    stock = 0 if rng.random() < 0.02 else rng.randrange(1, 11) if rng.random() < 0.05 else rng.randrange(20, 1001)
    prefix = {"beans": "BN", "cold-brew": "CB", "instant": "IN", "brewers": "GR", "accessories": "AC"}[kind]
    return f"{prefix}-{i:06d}", name, kind, price, price + rng.choice((0, 0, 5_000, 10_000)), stock, "", 0


def seed(db, size=10_000, rng_seed=7, now=None):
    """Loads the shop if the database is empty. Returns the number of products."""
    if not db.is_empty():
        return 0
    now = now or datetime.now(timezone.utc)
    rng = random.Random(rng_seed)
    products = [row + (1,) for row in RANGE]
    products += [generated_product(i, rng) for i in range(1, max(0, size - len(RANGE)) + 1)]
    sellable = [p for p in products[len(RANGE):] if p[5] >= 20]
    value_packs = []  # random packs of generated SKUs, so a big catalog has many packages too
    for n in range(1, size // 100 + 1):
        parts = {p[0]: (p, rng.choice((1, 1, 2))) for p in rng.sample(sellable, rng.randrange(2, 5))}
        off = rng.choice((1000, 1200, 1500))
        full = sum(p[3] * qty for p, qty in parts.values())
        value_packs.append((f"PK-{n:05d}", f"Value Pack {n} ({sum(q for _, q in parts.values())} items)",
                            package_price(full, off), [(sku, qty) for sku, (_, qty) in parts.items()], off))
    jars = [p[0] for p in products if p[2] == "instant" and "100 g" in p[1]]
    coupons = [c[:8] + (when(c[8], now), when(c[9], now)) + c[10:] for c in COUPONS]
    for n in range(1, size // 200 + 1):
        percent = rng.random() < 0.6
        coupons.append((f"PROMO{n:04d}", "percent" if percent else "flat", rng.choice((500, 1000, 1500)) if percent
                        else rng.choice((5_000, 10_000, 15_000)), 30_000 if percent else None, rng.choice((0, 49_900, 99_900)),
                        "all", "", 0, None, None, rng.choice((None, 1000, 10_000)), rng.choice((None, 1))))

    with db.transaction() as conn:
        conn.executemany("INSERT INTO products (sku, name, category, price_paise, mrp_paise, stock, description, featured) "
                         "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", products)
        conn.executemany("INSERT INTO bundles (sku, name, price_paise, description) VALUES (?, ?, ?, ?)",
                         [(sku, name, price, text) for sku, name, price, _, text in HAND_MADE])
        conn.executemany("INSERT INTO bundles (sku, name, price_paise, rule, off_bp) VALUES (?, ?, ?, 'VALUE', ?)",
                         [(sku, name, price, off) for sku, name, price, _, off in value_packs])
        conn.executemany("INSERT INTO bundle_items VALUES (?, ?, ?)",
                         [(sku, part, qty) for sku, _, _, parts, _ in HAND_MADE + value_packs for part, qty in parts])
        conn.executemany("INSERT INTO offers (id, label, kind, buy, get, size, price_paise, basis_points, category) "
                         "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", [o[:9] for o in OFFERS])
        conn.executemany("INSERT INTO offer_items VALUES ('B2G1-INSTANT', ?)", [(sku,) for sku in jars])
        conn.executemany("INSERT INTO offer_items VALUES ('CB-ANY3', ?)", [(r[0],) for r in RANGE if r[2] == "cold-brew"])
        conn.executemany("INSERT INTO coupons (code, kind, value, max_discount, order_above, applies_kind, applies_value, "
                         "combinable, starts_at, ends_at, max_uses, per_customer) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         coupons)
        conn.executemany("UPDATE coupons SET used_count = ? WHERE code = ?", [(n, code) for code, n in USED_UP.items()])
        if db.fts:
            conn.execute("INSERT INTO product_search (product_search) VALUES ('rebuild')")
    keep_offers_running(db, now)
    return len(products)


def keep_offers_running(db, now=None):
    """Sets the demo's offer and coupon dates relative to today, then reprices the packages to match:
    the running offers never run out, the upcoming ones stay upcoming and the ended one stays ended."""
    now = now or datetime.now(timezone.utc)
    with db.transaction() as conn:
        for offer in OFFERS:
            start, end = offer[9]
            conn.execute("UPDATE offers SET starts_at = ?, ends_at = ? WHERE id = ?", (when(start, now), when(end, now), offer[0]))
        for c in COUPONS:
            if isinstance(c[8], int) or isinstance(c[9], int):
                conn.execute("UPDATE coupons SET starts_at = ?, ends_at = ? WHERE code = ?", (when(c[8], now), when(c[9], now), c[0]))
    packages.refresh(db, iso(now))


if __name__ == "__main__":
    path, size = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 10_000
    print(seed(Database(path), size), "products")
