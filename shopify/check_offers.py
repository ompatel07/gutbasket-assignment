"""Checks every one of the 25 Buy X Get Y offers against Shopify's own discount engine.

    python shopify/check_offers.py

For each offer it prices a cart with just enough to qualify plus the item the offer gives, and checks
Shopify took the offer's percentage off that item, under the offer's own title. Then the hard cases:
the item alone (must stay full price), one cart that qualifies for all 25 offers at once, and the
per-order limits. Carts are priced with the Admin API's draftOrderCalculate with automatic discounts
on: nothing is created or saved, and the storefront's bot check is not involved.
Needs the CLI login to include write_draft_orders. Writes shopify/results/offers_check.json.
"""
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from catalog import OFFERS, skus  # noqa: E402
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

    passed = sum(r["ok"] for r in results)
    summary = {"checks": len(results), "passed": passed, "seconds": round(time.perf_counter() - started), "results": results}
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results" / "offers_check.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"{passed} of {len(results)} checks passed")
    return passed == len(results)


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
