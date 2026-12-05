"""The demo store's products and its 25 Buy X Get Y offers: one list that sets up the store, writes the
theme's offer snippets, and drives the tests.

Three parts:
- the core range (25 products) from the shop in `cart/` (shop/seed.py RANGE): the knowledge base's real
  items plus labelled samples. Prices there are in paise;
- 12 extras: 9 gifts that the offers give away, and 3 products so every offer has items of its own;
- the big range: 1,000 generated sample products in 4 product types, to run the store with a large
  catalogue (10,000 at first, trimmed: the extra 9,000 added nothing to the demo). Offers on the big range name a product TYPE,
  never thousands of ids: Shopify matches them through a collection, the theme by `product.type`.
"""
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "cart"))
from shop.seed import RANGE  # noqa: E402

TYPES = {"cold-brew": "Cold brew", "beans": "Coffee beans", "instant": "Instant coffee", "brewers": "Brewers",
         "accessories": "Accessories", "gifts": "Gifts & extras"}
USD_PER_INR = 1 / 85  # only if the store's currency is USD

GIFT = "A gift with some Buy X Get Y offers, also sold on its own. Sample item for the demo store."
EXTRAS = [  # sku, title, category, price and MRP in paise, stock, description
    ("GF-SCP-01", "Coffee Scoop (steel)", "gifts", 14_900, 14_900, 2_000, "Measures 10 g of ground coffee. " + GIFT),
    ("GF-CLP-02", "Bag Clips (pair)", "gifts", 9_900, 9_900, 2_000, "Keeps an open bag of coffee fresh. " + GIFT),
    ("GF-TOTE-01", "Daily Brew Tote Bag", "gifts", 39_900, 39_900, 2_000, "Cotton tote with the Daily Brew mark. " + GIFT),
    ("GF-CST-04", "Cork Coasters (set of 4)", "gifts", 24_900, 24_900, 2_000, "Natural cork, 10 cm across. " + GIFT),
    ("GF-DRP-05", "Drip Bag Sampler (5 bags)", "gifts", 19_900, 19_900, 2_000, "Five single-cup drip bags to try. " + GIFT),
    ("GF-CBT-02", "Cold Brew Taster (2 x 200 ml)", "gifts", 18_000, 18_000, 2_000, "Two Classic cold brews to try. " + GIFT),
    ("SY-VAN-250", "Vanilla Syrup (250 ml)", "gifts", 34_900, 34_900, 2_000, "For lattes and cold brew. " + GIFT),
    ("SY-CAR-250", "Caramel Syrup (250 ml)", "gifts", 34_900, 34_900, 2_000, "For lattes and cold brew. " + GIFT),
    ("SY-HZL-250", "Hazelnut Syrup (250 ml)", "gifts", 34_900, 34_900, 2_000, "For lattes and cold brew. " + GIFT),
    # Three more products, so that every one of the 25 offers has items of its own (see OFFERS).
    ("BN-HSE-250", "House Blend Beans (250 g)", "beans", 34_900, 39_900, 2_000,
     "A smooth everyday blend for any brewer. Sample item for the demo store."),
    ("CB-CON-1L", "Cold Brew Concentrate (1 litre)", "cold-brew", 79_900, 89_900, 2_000,
     "Mix one part with three parts milk or water: about 16 glasses. Sample item for the demo store."),
    ("IN-VAN-100", "Vanilla Instant Coffee (100 g jar)", "instant", 27_900, 29_900, 2_000,
     "Instant coffee with natural vanilla. Sample item for the demo store."),
]


# The demo shop's data (cart/shop/seed.py) has the coffee scale sold out, to show a sold-out item. Here the
# scale starts an offer (free tote bag), and an offer nobody can earn is a broken promise, so it is in stock.
IN_STOCK_HERE = {"AC-SCL-01": 2_000}


# One product in three sizes (variants), priced in dollars. Its offers are per size: two 100 g jars make a
# pair and the second is half price; a 100 g jar and a 200 g jar are not a pair.
SIZED = {"handle": "daily-brew-coffee-jar", "title": "Daily Brew Coffee Jar", "category": "instant", "option": "Size",
         "stock": 2_000, "description": "Our everyday instant coffee in three sizes. Buy two of the same size and the "
                                        "second is half price. Sample item for the demo store.",
         "sizes": [("CJ-100", "100 g", 2.00), ("CJ-200", "200 g", 3.50), ("CJ-500", "500 g", 8.00)]}


def products():
    """[{sku, title, type, category, price_inr, compare_inr, stock, description}]: the core range and the gifts.
    The sizes of SIZED come last, one entry per size, with the product they belong to and their size."""
    single = [{"sku": sku, "title": name, "type": TYPES[cat], "category": cat, "price_inr": price / 100,
               "compare_inr": mrp / 100, "stock": IN_STOCK_HERE.get(sku, stock), "description": description}
              for sku, name, cat, price, mrp, stock, description in list(RANGE) + EXTRAS]
    sizes = [{"sku": sku, "title": f"{SIZED['title']} ({size})", "type": TYPES[SIZED["category"]],
              "category": SIZED["category"], "price_inr": round(usd / USD_PER_INR, 2), "compare_inr": round(usd / USD_PER_INR, 2),
              "stock": SIZED["stock"], "description": SIZED["description"], "product": SIZED["handle"], "size": size,
              "price_usd": usd}
             for sku, size, usd in SIZED["sizes"]]
    return single + sizes


def handle(sku):
    """The product's handle: one per SKU, except the sizes of SIZED, which share their product's."""
    return SIZED["handle"] if sku in {s for s, _, _ in SIZED["sizes"]} else sku.lower()


# --- the big range ---------------------------------------------------------------------------------------
LOTS, BATCHES, RANGE_JARS, DRIP_BAGS = "Single-origin lots", "Cold brew batches", "Instant range", "Drip bags"
BIG_TYPES = {"LOT": LOTS, "BAT": BATCHES, "JAR": RANGE_JARS, "DRP": DRIP_BAGS}
BIG_SIZE = 1_000  # 10,000 at first; trimmed: a big catalogue added nothing to the demo
ORIGINS = "Chikmagalur Coorg Araku Wayanad Nilgiris Bababudangiri Yercaud Shevaroy Pulney Biligiri".split()
ROASTS = "Light Medium Dark Espresso".split()
FLAVOURS = "Classic Hazelnut Vanilla Caramel Mocha Cinnamon Coconut Orange Almond Cardamom".split()
SAMPLE = "Generated sample item: part of the big range that tests the store with a large catalogue."


def big_range(size=BIG_SIZE, seed=7):
    """The generated products, the same every time. Stock: 2% sold out, 5% nearly gone, the rest plenty."""
    rng = random.Random(seed)
    out = []
    for i in range(1, size + 1):
        prefix = rng.choice(("LOT", "LOT", "LOT", "BAT", "BAT", "JAR", "JAR", "DRP"))
        if prefix == "LOT":
            size_name, mult = rng.choice((("250 g", 1), ("500 g", 2), ("1 kg", 4)))
            title, price = f"{rng.choice(ORIGINS)} {rng.choice(ROASTS)} Roast, lot {i} ({size_name})", rng.choice((449, 499, 549, 599)) * mult
        elif prefix == "BAT":
            pack = rng.choice((6, 12))
            title, price = f"{rng.choice(FLAVOURS)} Cold Brew, batch {i} ({pack} x 200 ml)", 90 * pack
        elif prefix == "JAR":
            title, price = f"{rng.choice(FLAVOURS)} Instant Coffee, jar {i} (100 g)", rng.choice((199, 249, 299))
        else:
            bags = rng.choice((10, 20))
            title, price = f"{rng.choice(ORIGINS)} Drip Bags, box {i} ({bags} bags)", 35 * bags - 1
        roll = rng.random()
        stock = 0 if roll < 0.02 else rng.randrange(1, 11) if roll < 0.07 else rng.randrange(20, 1001)
        out.append({"sku": f"{prefix}-{i:05d}", "title": title, "type": BIG_TYPES[prefix], "price_inr": float(price),
                    "compare_inr": float(price), "stock": stock, "description": SAMPLE})
    return out


# --- the offers ------------------------------------------------------------------------------------------
def group(product_type):
    """Every product of one type (a Shopify collection by product type)."""
    return {"type": product_type}


def offer(id, title, buy, buy_qty, get, get_qty=1, percent=100, kind="gift", limit=1):
    return {"id": id, "title": title, "buy": buy, "buy_qty": buy_qty, "get": get, "get_qty": get_qty,
            "get_percent": percent, "kind": kind, "limit": limit}


# Every offer: buy `buy_qty` of `buy` and get `get_qty` of `get` at `get_percent` off. `buy` and `get` are a
# list of SKUs or a group (a product type). "gift" offers give a different item: the cart drawer adds it by
# itself when it is free (Shopify only applies the discount when the item is in the cart), and offers a
# one-click button when it is only discounted, so nobody pays for an item they did not choose. "same"
# offers give more of what the customer is buying: the drawer adds the free unit by itself too, as a copy
# of their cheapest item. A free item (tagged in the cart) never counts towards any offer. `limit`: uses
# per order (None = no limit). Shopify allows 25 active automatic discounts per store: this is all 25.
#
# NO ITEM IS IN TWO OFFERS. Shopify gives each unit in a cart to one offer only: a French Press that
# earned both "free mug" and "any brewer, free tote" got one of them, and the other "free" item was
# charged (check_offers.py found it). Two offers giving the same item do not both apply either. So every
# product and product type below belongs to exactly one offer, which keeps the drawer's arithmetic and
# Shopify's the same. tests/test_shopify_store.py checks it.
OFFERS = [
    # Second one half price, per size of one product (kind "pair"): buy 1 and 1 more of the SAME size is 50% off.
    # $2.00 + $2.00 = $3.00. Nothing is added for the shopper (they pay for the second one): the drawer shows
    # "Add 1 more". One discount per size, because one discount over all sizes would pair a 100 g with a 500 g.
    *[offer(f"jar-{sku[3:]}-pair", f"Buy 2 Coffee Jars ({size}), get the second at half price", [sku], 1, [sku],
            percent=50, kind="pair", limit=None) for sku, size, _ in SIZED["sizes"]],
    # Buy N, get M free on the same item.
    offer("jars-b2g1", "Buy 2 Instant Coffee jars, get 1 free", ["IN-100"], 2, ["IN-100"], kind="same", limit=None),
    offer("dark-b4g1", "Buy 4 bags of Dark Roast, get 1 free", ["BN-DRK-250"], 4, ["BN-DRK-250"], kind="same", limit=None),
    offer("hazelnut-b2g1", "Buy 2 Hazelnut cold brew 6-packs, get 1 free", ["CB-HZL-6"], 2, ["CB-HZL-6"], kind="same", limit=None),
    offer("concentrate-b2g1", "Buy 2 cold brew concentrates, get 1 free", ["CB-CON-1L"], 2, ["CB-CON-1L"], kind="same", limit=None),
    # A free gift.
    offer("press-mug", "Buy a French Press, get a Daily Brew mug free", ["GR-FRP-350"], 1, ["AC-MUG-350"]),
    offer("dripper-filters", "Buy a pour-over dripper, get paper filters free", ["GR-POUR-02"], 1, ["AC-FLT-100"]),
    offer("grinder-beans", "Buy a hand grinder, get Medium Roast beans free", ["AC-GRND-01"], 1, ["BN-MED-250"]),
    offer("tumbler-sticks", "Buy a steel tumbler, get instant coffee sticks free", ["AC-TMB-500"], 1, ["IN-STK-10"]),
    offer("scale-tote", "Buy a coffee scale, get a Daily Brew tote bag free", ["AC-SCL-01"], 1, ["GF-TOTE-01"]),
    offer("kilo-decaf", "Buy the 1 kg Medium Roast, get Decaf beans free", ["BN-MED-1K"], 1, ["BN-DCF-250"]),
    offer("vanilla-2-taster", "Buy 2 Vanilla cold brew 6-packs, get a cold brew taster free", ["CB-VAN-6"], 2, ["GF-CBT-02"]),
    offer("oat-2-coasters", "Buy 2 Oat Milk Cold Brew Latte 6-packs, get cork coasters free", ["CB-OAT-6"], 2, ["GF-CST-04"]),
    offer("coorg-2-clips", "Buy 2 bags of Coorg beans, get bag clips free", ["BN-COO-250"], 2, ["GF-CLP-02"]),
    offer("hazelnut-jars-syrup", "Buy 2 Hazelnut instant jars, get hazelnut syrup free", ["IN-HZL-100"], 2, ["SY-HZL-250"]),
    # Half price: one tap in the drawer.
    offer("moka-espresso", "Buy a moka pot, get espresso roast beans at half price", ["GR-MOKA-3"], 1, ["BN-ESP-250"], percent=50),
    offer("jar-classic", "Buy a cold brew jar, get a Classic 6-pack at half price", ["GR-CBJ-1L"], 1, ["CB-CLS-6"], percent=50),
    offer("mocha-caramel", "Buy a Mocha cold brew 6-pack, get caramel syrup at half price", ["CB-MOC-6"], 1, ["SY-CAR-250"],
          percent=50),
    offer("araku-vanilla", "Buy Araku single origin beans, get vanilla syrup at half price", ["BN-ARK-250"], 1, ["SY-VAN-250"],
          percent=50),
    # On the big range: one product type each, thousands of products.
    offer("lots-2-scoop", "Buy 2 single-origin lots, get a coffee scoop free", group(LOTS), 2, ["GF-SCP-01"]),
    offer("batches-b5g1", "Buy 5 cold brew batches, get 1 free", group(BATCHES), 5, group(BATCHES), kind="same", limit=None),
    offer("drip-b4g2", "Buy 4 boxes of drip bags, get 2 free", group(DRIP_BAGS), 4, group(DRIP_BAGS), get_qty=2,
          kind="same", limit=None),
    offer("range-3-sampler", "Buy 3 jars from the instant range, get a drip bag sampler free", group(RANGE_JARS), 3,
          ["GF-DRP-05"]),
]


# Coupon codes, in the store's currency (USD). The cart drawer shows how much more to spend for each and
# applies it with one tap. One order coupon at a time (they do not combine with each other); free shipping
# combines with any of them, and every coupon combines with the Buy X Get Y offers.
COUPONS = [
    {"code": "SAVE5", "title": "$5 off orders over $30", "kind": "amount", "value": 5, "minimum": 30},
    {"code": "BREW10", "title": "10% off orders over $50", "kind": "percent", "value": 10, "minimum": 50},
    {"code": "BREW15", "title": "15% off orders over $100", "kind": "percent", "value": 15, "minimum": 100},
    {"code": "FREESHIP", "title": "Free shipping on orders over $25", "kind": "shipping", "value": None, "minimum": 25},
]


def skus(items):
    """The SKUs named in a buy or get list (none for a group)."""
    return [] if isinstance(items, dict) else list(items)
