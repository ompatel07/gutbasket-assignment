"""Fills an empty database: Daily Brew's real products, packages, offer and coupons (from the KB), plus
generated SKUs up to any catalog size. Deterministic: the same size always gives the same catalog.

    python -m shop.seed data/cart.db 100000
"""
import random
import sys

from shop.db import Database

# kb-012, kb-015, kb-016: the real catalog and offers.
REAL_PRODUCTS = [
    ("CB-CLS-6", "Classic Cold Brew 200 ml x 6 pack", "cold-brew", 54_000, 60_000),
    ("CB-HZL-6", "Hazelnut Cold Brew 200 ml x 6 pack", "cold-brew", 60_000, 66_000),
    ("BN-MED-250", "Medium Roast Coffee Beans 250 g", "beans", 39_900, 39_900),
    ("BN-DRK-250", "Dark Roast Coffee Beans 250 g", "beans", 39_900, 39_900),
    ("BN-DCF-250", "Decaf Coffee Beans 250 g", "beans", 39_900, 39_900),
    ("IN-100", "Instant Coffee 100 g jar", "instant", 24_900, 24_900),
]
REAL_BUNDLES = [
    ("PK-STARTER", "Starter Kit: beans, instant coffee and a Classic 6-pack", 99_900,
     [("BN-MED-250", 1), ("IN-100", 1), ("CB-CLS-6", 1)]),
    ("PK-CB-12", "Cold Brew Party Pack: two Classic 6-packs", 99_900, [("CB-CLS-6", 2)]),
    ("PK-DUO", "Cold Brew Duo: one Classic and one Hazelnut 6-pack", 1_05_000, [("CB-CLS-6", 1), ("CB-HZL-6", 1)]),
]
# code, kind, value, max_discount, order_above, applies_kind, applies_value, combinable, starts, ends, max_uses, per_customer
REAL_COUPONS = [
    ("BREW15", "percent", 1500, None, 49_900, "all", "", 0, None, None, None, 1),
    ("FLAT100", "flat", 10_000, None, 99_900, "all", "", 1, None, None, None, None),
    ("BUNDLE10", "percent", 1000, 30_000, 0, "bundles", "", 1, None, None, None, None),
    ("BEANS20", "percent", 2000, 50_000, 0, "category", "beans", 0, None, None, 5000, None),
    ("LAUNCH50", "flat", 5_000, None, 0, "all", "", 0, None, None, 100, 1),
    ("DIWALI10", "percent", 1000, 20_000, 0, "all", "", 0, "2025-10-01T00:00:00Z", "2025-11-15T23:59:59Z", None, None),
]

ORIGINS = "Chikmagalur Coorg Araku Wayanad Nilgiris Bababudangiri Yercaud Shevaroy Pulney Biligiri".split()
ROASTS = "Light Medium Dark Espresso French Vienna".split()
FLAVOURS = "Classic Hazelnut Vanilla Caramel Mocha Cinnamon Coconut Orange Almond Cardamom".split()
GEAR = "French-Press Pour-Over-Dripper Moka-Pot Grinder Kettle Tumbler Mug Scale Filter-Papers Cold-Brew-Jar".split()
COLOURS = "Black White Steel Copper Green Blue Red Sand".split()
SIZES = (("250 g", 1), ("500 g", 2), ("1 kg", 4))


def generated_product(i, rng):
    kind = rng.choice(("beans", "beans", "cold-brew", "instant", "gear"))
    if kind == "beans":
        size, mult = rng.choice(SIZES)
        name, price = f"{rng.choice(ORIGINS)} {rng.choice(ROASTS)} Roast Beans {size} lot {i}", 34_900 * mult
    elif kind == "cold-brew":
        pack = rng.choice((6, 12, 24))
        name, price = f"{rng.choice(FLAVOURS)} Cold Brew 200 ml x {pack} batch {i}", 9_000 * pack
    elif kind == "instant":
        name, price = f"{rng.choice(FLAVOURS)} Instant Coffee 100 g jar {i}", rng.choice((19_900, 24_900, 29_900))
    else:
        name, price = f"{rng.choice(GEAR).replace('-', ' ')} {rng.choice(COLOURS)} model {i}", rng.randrange(29_900, 4_99_900, 100)
    stock = 0 if rng.random() < 0.02 else rng.randrange(1, 11) if rng.random() < 0.05 else rng.randrange(20, 1001)
    prefix = {"beans": "BN", "cold-brew": "CB", "instant": "IN", "gear": "GR"}[kind]
    return f"{prefix}-{i:06d}", name, kind, price, price + rng.choice((0, 0, 5_000, 10_000)), stock


def seed(db, size=10_000, rng_seed=7):
    """Loads the catalog if the database is empty. Returns the number of products."""
    if not db.is_empty():
        return 0
    rng = random.Random(rng_seed)
    products = [(sku, name, cat, price, mrp, 5_000) for sku, name, cat, price, mrp in REAL_PRODUCTS]
    products += [generated_product(i, rng) for i in range(1, max(0, size - len(REAL_PRODUCTS)) + 1)]
    sellable = [p for p in products[len(REAL_PRODUCTS):] if p[5] >= 20]
    bundles = list(REAL_BUNDLES)
    for n in range(1, size // 100 + 1):
        parts = {p[0]: (p, rng.choice((1, 1, 2))) for p in rng.sample(sellable, rng.randrange(2, 5))}
        full = sum(p[3] * qty for p, qty in parts.values())
        price = max(100, full * rng.randrange(80, 91) // 100 // 100 * 100)
        bundles.append((f"PK-{n:05d}", f"Value Pack {n} ({sum(qty for _, qty in parts.values())} items)",
                        price, [(sku, qty) for sku, (_, qty) in parts.items()]))
    instant = [p[0] for p in products if p[2] == "instant" and "100 g" in p[1]]
    coupons = list(REAL_COUPONS)
    for n in range(1, size // 200 + 1):
        percent = rng.random() < 0.6
        coupons.append((f"PROMO{n:04d}", "percent" if percent else "flat", rng.choice((500, 1000, 1500)) if percent
                        else rng.choice((5_000, 10_000, 15_000)), 30_000 if percent else None, rng.choice((0, 49_900, 99_900)),
                        "all", "", 0, None, None, rng.choice((None, 1000, 10_000)), rng.choice((None, 1))))

    with db.transaction() as conn:
        conn.executemany("INSERT INTO products VALUES (?, ?, ?, ?, ?, ?, 1)", products)
        conn.executemany("INSERT INTO bundles VALUES (?, ?, ?, 1)", [(sku, name, price) for sku, name, price, _ in bundles])
        conn.executemany("INSERT INTO bundle_items VALUES (?, ?, ?)",
                         [(sku, part, qty) for sku, _, _, parts in bundles for part, qty in parts])
        conn.execute("INSERT INTO offers VALUES ('B2G1-INSTANT', 'Buy 2 get 1 free on 100 g instant jars', 2, 1, 1)")
        conn.executemany("INSERT INTO offer_items VALUES ('B2G1-INSTANT', ?)", [(sku,) for sku in instant])
        conn.executemany("INSERT INTO coupons (code, kind, value, max_discount, order_above, applies_kind, applies_value, "
                         "combinable, starts_at, ends_at, max_uses, per_customer) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         coupons)
        conn.execute("INSERT INTO product_search (product_search) VALUES ('rebuild')")
    return len(products)


if __name__ == "__main__":
    path, size = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 10_000
    print(seed(Database(path), size), "products")
