"""Creates the 25 Buy X Get Y offers as Shopify automatic discounts (catalog.OFFERS), then the coupon codes
(catalog.COUPONS). Safe to run again: an offer or coupon that already exists is updated, not duplicated.

    python shopify/offers.py              # offers and coupons
    python shopify/offers.py --coupons    # only the coupons
    python shopify/offers.py --remove-others   # first delete Buy X Get Y discounts not in catalog.OFFERS

An offer on a list of SKUs names those variants. An offer on a group (a product type, such as the
3,736 single-origin lots) names the type's collection, so Shopify keeps it right as products come and go.
Shopify allows 25 active automatic discounts per store.
"""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from catalog import COUPONS, OFFERS, skus  # noqa: E402
from store import collection_ids, core_variants, run  # noqa: E402

FIELDS = """automaticDiscountNode { id } userErrors { field message }"""
LIMIT = 25


def existing():
    """{title: discount gid} for the automatic discounts already in the store."""
    data = run("""query { automaticDiscountNodes(first: 100) { nodes { id automaticDiscount {
        ... on DiscountAutomaticBxgy { title } } } } }""")
    return {n["automaticDiscount"]["title"]: n["id"] for n in data["automaticDiscountNodes"]["nodes"]
            if n["automaticDiscount"] and n["automaticDiscount"].get("title")}


def items(side, ids, collections):
    if isinstance(side, dict):
        return {"collections": {"add": [collections[side["type"]]]}}
    return {"products": {"productVariantsToAdd": [ids[s] for s in side]}}


def discount_input(offer, ids, collections, now):
    data = {
        "title": offer["title"],
        "startsAt": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "endsAt": (now + timedelta(days=90)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        # Every offer can apply alongside the others, on different items, and alongside order discounts.
        "combinesWith": {"productDiscounts": True, "orderDiscounts": True, "shippingDiscounts": True},
        "customerBuys": {"items": items(offer["buy"], ids, collections), "value": {"quantity": str(offer["buy_qty"])}},
        "customerGets": {"items": items(offer["get"], ids, collections),
                         "value": {"discountOnQuantity": {"quantity": str(offer["get_qty"]),
                                                          "effect": {"percentage": offer["get_percent"] / 100}}}},
    }
    if offer["limit"]:
        data["usesPerOrderLimit"] = str(offer["limit"])
    return data


def coupon_input(coupon, now):
    """A code discount: an order coupon (amount or percentage) or free shipping, with a minimum subtotal."""
    data = {
        "title": coupon["title"], "code": coupon["code"], "context": {"all": "ALL"},
        "startsAt": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "endsAt": (now + timedelta(days=90)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "minimumRequirement": {"subtotal": {"greaterThanOrEqualToSubtotal": str(coupon["minimum"])}},
    }
    if coupon["kind"] == "shipping":
        data["destination"] = {"all": True}
        data["combinesWith"] = {"productDiscounts": True, "orderDiscounts": True, "shippingDiscounts": False}
        return data
    value = ({"percentage": coupon["value"] / 100} if coupon["kind"] == "percent"
             else {"discountAmount": {"amount": str(coupon["value"]), "appliesOnEachItem": False}})
    data["customerGets"] = {"value": value, "items": {"all": True}}
    data["combinesWith"] = {"productDiscounts": True, "orderDiscounts": False, "shippingDiscounts": True}
    return data


def coupons(now):
    """Creates or updates the coupon codes (catalog.COUPONS). They do not count towards the 25 automatic offers."""
    for coupon in COUPONS:
        found = run("""query($code: String!) { codeDiscountNodeByCode(code: $code) { id } }""",
                    {"code": coupon["code"]})["codeDiscountNodeByCode"]
        kind = "FreeShipping" if coupon["kind"] == "shipping" else "Basic"
        field = "freeShippingCodeDiscount" if kind == "FreeShipping" else "basicCodeDiscount"
        data = coupon_input(coupon, now)
        if found:
            run(f"""mutation($id: ID!, $input: DiscountCode{kind}Input!) {{ discountCode{kind}Update(id: $id, {field}: $input) {{
                codeDiscountNode {{ id }} userErrors {{ field message }} }} }}""", {"id": found["id"], "input": data}, mutation=True)
            print("updated  coupon", coupon["code"])
        else:
            run(f"""mutation($input: DiscountCode{kind}Input!) {{ discountCode{kind}Create({field}: $input) {{
                codeDiscountNode {{ id }} userErrors {{ field message }} }} }}""", {"input": data}, mutation=True)
            print("created  coupon", coupon["code"])


def remove(titles, have):
    """Deletes Buy X Get Y discounts that are no longer in catalog.OFFERS (an old set of offers)."""
    for title in titles:
        run("""mutation($id: ID!) { discountAutomaticDelete(id: $id) { deletedAutomaticDiscountId
            userErrors { field message } } }""", {"id": have[title]}, mutation=True)
        print("removed ", title)


def main():
    if "--coupons" in sys.argv:
        return coupons(datetime.now(timezone.utc))
    ids, collections, have, now = core_variants(), collection_ids(), existing(), datetime.now(timezone.utc)
    missing = sorted({s for o in OFFERS for s in skus(o["buy"]) + skus(o["get"])} - set(ids))
    groups = sorted({side["type"] for o in OFFERS for side in (o["buy"], o["get"]) if isinstance(side, dict)} - set(collections))
    if missing or groups:
        sys.exit(f"Missing from the store: {missing + groups}. Run python shopify/seed.py first.")
    others = [title for title in have if title not in {o["title"] for o in OFFERS}]
    if others and "--remove-others" in sys.argv:
        remove(others, have)
        others = []
    if len(OFFERS) + len(others) > LIMIT:
        sys.exit(f"Shopify allows {LIMIT} active automatic discounts; the store has {len(others)} others: {others}. "
                 "If they are old offers from this script, run again with --remove-others to delete them.")
    for offer in OFFERS:
        data = discount_input(offer, ids, collections, now)
        if offer["title"] in have:
            run(f"""mutation($id: ID!, $input: DiscountAutomaticBxgyInput!) {{
                discountAutomaticBxgyUpdate(id: $id, automaticBxgyDiscount: $input) {{ {FIELDS} }} }}""",
                {"id": have[offer["title"]], "input": data}, mutation=True)
            print("updated ", offer["title"])
        else:
            run(f"""mutation($input: DiscountAutomaticBxgyInput!) {{
                discountAutomaticBxgyCreate(automaticBxgyDiscount: $input) {{ {FIELDS} }} }}""",
                {"input": data}, mutation=True)
            print("created ", offer["title"])
    print(len(OFFERS), "Buy X Get Y offers live until", (now + timedelta(days=90)).date())
    coupons(now)


if __name__ == "__main__":
    main()
