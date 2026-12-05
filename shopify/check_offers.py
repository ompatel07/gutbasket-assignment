"""Checks every one of the 25 Buy X Get Y offers against Shopify's own discount engine.

    python shopify/check_offers.py

For each offer it prices a cart with just enough to qualify plus the item the offer gives, and checks
Shopify took the offer's percentage off that item, under the offer's own title. Then the hard cases:
the item alone (must stay full price), one cart that qualifies for all 25 offers at once, and the
per-order limits. Last, the carts the drawer itself builds: random carts around every offer's threshold
go through the drawer's own rules (bxgy-core.js, in Node), and Shopify prices each cart without and with
the free items the drawer added: the two bills must be the same, so the free items cost nothing. And the
coupon minimums: Shopify counts them on the price after the free items, as the drawer's "Spend $X more" does.
Carts are priced with the Admin API's draftOrderCalculate with automatic discounts on: nothing is
created or saved, and the storefront's bot check is not involved.
Needs the CLI login to include write_draft_orders. Writes shopify/results/offers_check.json.
"""
import json
import random
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from catalog import BIG_TYPES, COUPONS, OFFERS, skus  # noqa: E402
from store import core_variants, run  # noqa: E402

CALCULATE = """mutation($input: DraftOrderInput!) { draftOrderCalculate(input: $input) { calculatedDraftOrder {
  lineItems { uuid sku quantity originalUnitPriceSet { shopMoney { amount } } }
  platformDiscounts { title totalAmountPriceSet { shopMoney { amount } }
    allocations { quantity reductionAmountSet { shopMoney { amount } } target { ... on CalculatedDraftOrderLineItem { sku } } } }
} userErrors { field message } } }"""


def price(lines):
    """{offer title: {sku: amount off}} and the unit prices, for a cart of (variant gid, quantity, gift tag)."""
    items = [{"variantId": v, "quantity": q, **({"customAttributes": [{"key": "_bxgy_gift", "value": tag}]} if tag else {})}
             for v, q, tag in lines]
    data = run(CALCULATE, {"input": {"lineItems": items, "acceptAutomaticDiscounts": True}}, mutation=True)
    order = data["draftOrderCalculate"]["calculatedDraftOrder"]
    units = {l["sku"]: float(l["originalUnitPriceSet"]["shopMoney"]["amount"]) for l in order["lineItems"]}
    off = {}
    for d in order["platformDiscounts"]:
        for a in d["allocations"]:
            sku = (a.get("target") or {}).get("sku")
            off.setdefault(d["title"], {}).setdefault(sku, 0.0)
            off[d["title"]][sku] += float(a["reductionAmountSet"]["shopMoney"]["amount"])
    return off, units


GROUP_CACHE = {}


def group_variants(product_type, n=2):
    """In-stock products of one type: (variant gid, sku)."""
    if product_type not in GROUP_CACHE:
        data = run("""query($q: String!) { products(first: 4, query: $q) { nodes { variants(first: 1) { nodes { id sku } } } } }""",
                   {"q": f"product_type:'{product_type}' AND inventory_total:>50"})
        GROUP_CACHE[product_type] = [(p["variants"]["nodes"][0]["id"], p["variants"]["nodes"][0]["sku"])
                                     for p in data["products"]["nodes"]]
    return GROUP_CACHE[product_type][:n]


def offer_cart(offer, ids):
    """The smallest cart that earns the offer: [(variant gid, quantity, gift tag)] and the SKU that should be discounted."""
    if isinstance(offer["buy"], dict):
        (buy, _), *_ = group_variants(offer["buy"]["type"], 1)
    else:
        buy = ids[skus(offer["buy"])[0]]
    if offer["kind"] == "gift":
        get_sku = skus(offer["get"])[0]
        return [(buy, offer["buy_qty"], None), (ids[get_sku], offer["get_qty"], offer["id"])], get_sku
    if isinstance(offer["get"], dict):  # a different product of the same type gets the discount
        (_, _), (get, get_sku) = group_variants(offer["get"]["type"], 2)
        return [(buy, offer["buy_qty"], None), (get, offer["get_qty"], None)], get_sku
    return [(buy, offer["buy_qty"] + offer["get_qty"], None)], skus(offer["get"])[0]


def expected_off(offer, units, sku, uses=1):
    return round(units[sku] * offer["get_qty"] * uses * offer["get_percent"] / 100, 2)


# --- 5. the carts the drawer builds -------------------------------------------------------------------------
LINES_CALC = """mutation($input: DraftOrderInput!) { draftOrderCalculate(input: $input) { calculatedDraftOrder {
  lineItems { uuid sku quantity customAttributes { key value } originalUnitPriceSet { shopMoney { amount } } }
  platformDiscounts { title allocations { reductionAmountSet { shopMoney { amount } }
    target { ... on CalculatedDraftOrderLineItem { uuid } } } }
} userErrors { field message } } }"""
VARIANT = "gid://shopify/ProductVariant/"


def shop_pool():
    """{variant id: (sku, product type, price in cents)}: the core range and 3 in-stock products per big type."""
    nodes = run("""query { products(first: 100, query: "tag_not:'Big range'") { nodes { productType
        variants(first: 10) { nodes { id sku price } } } } }""")["products"]["nodes"]  # every size of a sized product
    for product_type in BIG_TYPES.values():
        nodes += run("""query($q: String!) { products(first: 3, query: $q) { nodes { productType
            variants(first: 1) { nodes { id sku price } } } } }""",
                     {"q": f"product_type:'{product_type}' AND inventory_total:>50"})["products"]["nodes"]
    return {int(v["id"].rsplit("/", 1)[1]): (v["sku"], p["productType"], round(float(v["price"]) * 100))
            for p in nodes for v in p["variants"]["nodes"]}


def shopper_carts(pool, ids, count=40, seed=7):
    """Random carts of the customer's own lines around the offers' thresholds (one short, exact, one over),
    with mixed prices inside a product type."""
    rng = random.Random(seed)
    by_type = {}
    for vid, (_, product_type, _) in pool.items():
        by_type.setdefault(product_type, []).append(vid)
    carts = []
    for _ in range(count):
        lines = {}
        for offer in rng.sample(OFFERS, rng.randint(1, 3)):
            choices = (by_type.get(offer["buy"]["type"], []) if isinstance(offer["buy"], dict)
                       else [int(ids[s].rsplit("/", 1)[1]) for s in skus(offer["buy"])])
            quantity = max(1, offer["buy_qty"] + rng.randint(-1, offer["get_qty"] + 1))
            for _ in range(quantity):
                vid = rng.choice(choices)
                lines[vid] = lines.get(vid, 0) + 1
        carts.append([{"variant_id": vid, "product_type": pool[vid][1], "original_price": pool[vid][2], "quantity": q}
                      for vid, q in lines.items()])
    return carts


def drawer_result(carts):
    """The carts after the drawer's rules (bxgy-core.js run in Node, with the store's offers)."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "carts.json"
        path.write_text(json.dumps(carts), encoding="utf-8")
        done = subprocess.run(["node", str(HERE / "tests" / "drawer_carts.mjs"), str(path)],
                              capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(done.stdout)


def bill(cart):
    """What Shopify charges for these cart lines with every automatic offer, in dollars, and the full price."""
    items = [{"variantId": f"{VARIANT}{l['variant_id']}", "quantity": l["quantity"],
              **({"customAttributes": [{"key": "_bxgy_gift", "value": l["gift"]}]} if l["gift"] else {})} for l in cart]
    order = run(LINES_CALC, {"input": {"lineItems": items, "acceptAutomaticDiscounts": True}},
                mutation=True)["draftOrderCalculate"]["calculatedDraftOrder"]
    full = sum(float(l["originalUnitPriceSet"]["shopMoney"]["amount"]) * l["quantity"] for l in order["lineItems"])
    off = sum(float(a["reductionAmountSet"]["shopMoney"]["amount"]) for d in order["platformDiscounts"] for a in d["allocations"])
    return round(full - off, 2), round(full, 2)


def free_lines_are_free(cart):
    """Prices one drawer cart twice in Shopify: the customer's own lines alone, then with the free items the
    drawer added. The free items are free when they change the bill by nothing. Where Shopify puts the
    discount does not matter: for "buy N, get M" it may take it off a customer's unit at the same price."""
    without, full_without = bill([l for l in cart if not l["gift"]])
    with_free, full_with = bill(cart)
    return abs(with_free - without) < 0.01, {
        "lines": len(cart), "free_lines": sum(1 for l in cart if l["gift"]),
        "free_items_worth": round(full_with - full_without, 2),
        "bill_without_free_items": without, "bill_with_free_items": with_free}


COUPON_CALC = """mutation($input: DraftOrderInput!) { draftOrderCalculate(input: $input) { calculatedDraftOrder {
  lineItems { quantity originalUnitPriceSet { shopMoney { amount } } }
  platformDiscounts { title totalAmountPriceSet { shopMoney { amount } } }
} userErrors { field message } } }"""


def coupon_counts_after_free_items(variant, quantity, coupon):
    """Prices one item with a coupon code. True when Shopify applied the code exactly when the price after
    the automatic offers reaches the coupon's minimum, which is the rule the drawer shows."""
    order = run(COUPON_CALC, {"input": {"lineItems": [{"variantId": variant, "quantity": quantity}],
                                        "acceptAutomaticDiscounts": True, "discountCodes": [coupon["code"]]}},
                mutation=True)["draftOrderCalculate"]["calculatedDraftOrder"]
    full = sum(float(l["originalUnitPriceSet"]["shopMoney"]["amount"]) * l["quantity"] for l in order["lineItems"])
    offers_off = sum(float(d["totalAmountPriceSet"]["shopMoney"]["amount"]) for d in order["platformDiscounts"]
                     if d["title"] != coupon["code"])
    applied = any(d["title"] == coupon["code"] for d in order["platformDiscounts"])
    after = round(full - offers_off, 2)
    return applied == (after >= coupon["minimum"]), {"full": round(full, 2), "after_free_items": after,
                                                     "minimum": coupon["minimum"], "applied": applied}


def main():
    ids = core_variants()
    results, started = [], time.perf_counter()

    def record(name, ok, detail):
        results.append({"check": name, "ok": ok, **detail})
        print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  {json.dumps(detail)[:300]}"), flush=True)

    # 1. Each offer on its own.
    for offer in OFFERS:
        lines, sku = offer_cart(offer, ids)
        off, units = price(lines)
        got = round(sum(off.get(offer["title"], {}).values()), 2)
        want = expected_off(offer, units, sku)
        # Same-group offers on mixed prices: Shopify may pick the cheaper unit; accept any unit's share.
        cheapest = min(units.values()) * offer["get_qty"] * offer["get_percent"] / 100
        ok = abs(got - want) < 0.02 or (offer["kind"] == "same" and abs(got - round(cheapest, 2)) < 0.02)
        record(f"offer: {offer['title']}", ok, {"off": got, "expected": want})

    # 1b. "Second one half price" pairs only within one size, and every 2nd unit counts.
    pairs = [o for o in OFFERS if o["kind"] == "pair"]
    if len(pairs) > 1:
        small, large = (skus(o["buy"])[0] for o in pairs[:2])
        off, units = price([(ids[small], 1, None), (ids[large], 1, None)])
        got = round(sum(sum(v.values()) for v in off.values()), 2)
        record(f"pair: one {small} and one {large} are not a pair", got < 0.01, {"off": got})
        off, units = price([(ids[small], 4, None)])
        got = round(sum(off.get(pairs[0]["title"], {}).values()), 2)
        want = expected_off(pairs[0], units, small, uses=2)
        record(f"pair: 4 x {small}, 2 of them at half price (${units[small]:.2f} each)", abs(got - want) < 0.02,
               {"off": got, "expected": want})

    # 2. The free item alone stays full price.
    for offer in [o for o in OFFERS if o["kind"] == "gift"][:5]:
        get_sku = skus(offer["get"])[0]
        off, _ = price([(ids[get_sku], 1, offer["id"])])
        record(f"alone, {get_sku} is not discounted by '{offer['title']}'", offer["title"] not in off, {"discounts": list(off)})

    # 3. Per-order limits: twice the qualifying amount still gives the limit, not more.
    for offer in [o for o in OFFERS if o["kind"] == "gift" and o["limit"] and not isinstance(o["buy"], dict)][:4]:
        buy = ids[skus(offer["buy"])[0]]
        get_sku = skus(offer["get"])[0]
        lines = [(buy, offer["buy_qty"] * (offer["limit"] + 1), None),
                 (ids[get_sku], offer["get_qty"] * (offer["limit"] + 1), offer["id"])]
        off, units = price(lines)
        got = round(sum(off.get(offer["title"], {}).values()), 2)
        want = expected_off(offer, units, get_sku, uses=offer["limit"])
        record(f"limit {offer['limit']}: '{offer['title']}' stops at the limit", abs(got - want) < 0.02, {"off": got, "expected": want})

    # 4. One cart that earns all 25 offers at once.
    lines = []
    for offer in OFFERS:
        cart, _ = offer_cart(offer, ids)
        lines += cart
    off, units = price(lines)
    missing = [o["title"] for o in OFFERS if o["title"] not in off]
    record(f"one cart, {len(lines)} lines: all {len(OFFERS)} offers apply together", not missing,
           {"applied": len(off), "missing": missing})

    # 5. The carts the drawer really builds: random carts around every offer's threshold, the drawer's own
    #    rules add the free items, then Shopify prices the cart with and without them. Same bill = free.
    pool = shop_pool()
    carts = drawer_result(shopper_carts(pool, ids))
    for n, cart in enumerate(carts, 1):
        if not any(l["gift"] for l in cart):
            continue
        ok, detail = free_lines_are_free(cart)
        record(f"drawer cart {n}: the {detail['free_lines']} free line(s) worth ${detail['free_items_worth']} "
               "add $0 to Shopify's bill", ok, detail)

    # 6. Coupon minimums count the price after the free items. The drawer's "Spend $X more" and its Apply
    #    button use the same number (cart.items_subtotal_price), so it never offers a coupon Shopify refuses.
    #    Cold brew concentrates, buy 2 get 1 free: carts whose full price passes the minimum and whose price
    #    after the free ones does not, and carts that pass both.
    coupons = {c["code"]: c for c in COUPONS}
    for quantity, code in [(6, "BREW10"), (9, "BREW10"), (4, "SAVE5"), (6, "SAVE5")]:
        ok, detail = coupon_counts_after_free_items(ids["CB-CON-1L"], quantity, coupons[code])
        record(f"coupon {code} on {quantity} concentrates (${detail['full']} full, ${detail['after_free_items']} after "
               f"the free ones): {'applied' if detail['applied'] else 'refused'}, as the drawer says", ok, detail)

    passed = sum(r["ok"] for r in results)
    summary = {"checks": len(results), "passed": passed, "seconds": round(time.perf_counter() - started), "results": results}
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results" / "offers_check.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"{passed} of {len(results)} checks passed")
    return passed == len(results)


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
