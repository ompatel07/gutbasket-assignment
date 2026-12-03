"""Writes the shop's packages, offers and coupons as Shopify Admin GraphQL mutations.

On Shopify, the cart and checkout belong to Shopify, so this engine does not replace them: the same
rules are created in the store instead, and Shopify applies them in the cart and at checkout, in a
Liquid theme and in Hydrogen alike (see SHOPIFY.md). This file does not call Shopify. It writes each
mutation with its variables, checked against the Admin API input types copied below, ready for any
Admin API client. Rules Shopify's own discount types cannot express (mix and match, caps on a
percentage, the best mix of competing offers) are listed separately, for a Shopify Function.

    python -m shop.shopify data/cart.db                     # placeholders where store IDs go
    python -m shop.shopify data/cart.db --ids ids.json --out shopify_plan.json

ids.json maps our SKUs and categories to the store's IDs:
    {"variants": {"CB-CLS-6": "gid://shopify/ProductVariant/1"}, "products": {"CB-CLS-6": "gid://shopify/Product/1"},
     "collections": {"beans": "gid://shopify/Collection/1"}}
The LOOKUP query in the output finds the variant and product IDs by SKU.
"""
import argparse
import json
import sys
from datetime import datetime, timezone

# Admin GraphQL input types, copied from the Admin API schema on 2026-12-03 (field names only). Every
# payload below is checked against them, so a misspelt or invented field fails here, not in the store.
SCHEMA = {
    "DiscountCodeBasicInput": {"appliesOncePerCustomer": None, "code": None, "combinesWith": "DiscountCombinesWithInput",
                               "context": "DiscountContextInput", "customerGets": "DiscountCustomerGetsInput", "endsAt": None,
                               "minimumRequirement": "DiscountMinimumRequirementInput", "recurringCycleLimit": None,
                               "startsAt": None, "tags": None, "title": None, "usageLimit": None},
    "DiscountAutomaticBasicInput": {"combinesWith": "DiscountCombinesWithInput", "context": "DiscountContextInput",
                                    "customerGets": "DiscountCustomerGetsInput", "endsAt": None,
                                    "minimumRequirement": "DiscountMinimumRequirementInput", "recurringCycleLimit": None,
                                    "startsAt": None, "tags": None, "title": None},
    "DiscountAutomaticBxgyInput": {"combinesWith": "DiscountCombinesWithInput", "context": "DiscountContextInput",
                                   "customerBuys": "DiscountCustomerBuysInput", "customerGets": "DiscountCustomerGetsInput",
                                   "endsAt": None, "startsAt": None, "tags": None, "title": None, "usesPerOrderLimit": None},
    "DiscountAutomaticAppInput": {"appliesOnOneTimePurchase": None, "appliesOnSubscription": None,
                                  "combinesWith": "DiscountCombinesWithInput", "context": "DiscountContextInput",
                                  "discountClasses": None, "endsAt": None, "functionHandle": None, "metafields": "MetafieldInput",
                                  "recurringCycleLimit": None, "startsAt": None, "tags": None, "title": None},
    "DiscountCustomerGetsInput": {"appliesOnOneTimePurchase": None, "appliesOnSubscription": None,
                                  "items": "DiscountItemsInput", "value": "DiscountCustomerGetsValueInput"},
    "DiscountCustomerGetsValueInput": {"discountAmount": "DiscountAmountInput", "discountOnQuantity": "DiscountOnQuantityInput",
                                       "percentage": None},
    "DiscountOnQuantityInput": {"effect": "DiscountEffectInput", "quantity": None},
    "DiscountEffectInput": {"amount": None, "percentage": None},
    "DiscountAmountInput": {"amount": None, "appliesOnEachItem": None},
    "DiscountItemsInput": {"all": None, "collections": "DiscountCollectionsInput", "products": "DiscountProductsInput"},
    "DiscountProductsInput": {"productVariantsToAdd": None, "productVariantsToRemove": None, "productsToAdd": None,
                              "productsToRemove": None},
    "DiscountCollectionsInput": {"add": None, "remove": None},
    "DiscountCustomerBuysInput": {"isOneTimePurchase": None, "isSubscription": None, "items": "DiscountItemsInput",
                                  "value": "DiscountCustomerBuysValueInput"},
    "DiscountCustomerBuysValueInput": {"amount": None, "quantity": None},
    "DiscountContextInput": {"all": None, "customerSegments": None, "customers": None, "markets": None},
    "DiscountCombinesWithInput": {"orderDiscounts": None, "productDiscounts": None,
                                  "productDiscountsWithTagsOnSameCartLine": None, "shippingDiscounts": None},
    "DiscountMinimumRequirementInput": {"quantity": "DiscountMinimumQuantityInput", "subtotal": "DiscountMinimumSubtotalInput"},
    "DiscountMinimumSubtotalInput": {"greaterThanOrEqualToSubtotal": None},
    "DiscountMinimumQuantityInput": {"greaterThanOrEqualToQuantity": None},
    "ProductBundleCreateInput": {"components": "ProductBundleComponentInput", "consolidatedOptions": None, "title": None},
    "ProductBundleComponentInput": {"optionSelections": None, "productId": None, "quantity": None, "quantityOption": None},
    "MetafieldInput": {"id": None, "key": None, "namespace": None, "type": None, "value": None},
}
ONE_OF = {"DiscountContextInput", "DiscountItemsInput", "DiscountCustomerGetsValueInput"}

CODE_BASIC = ("mutation CreateCode($input: DiscountCodeBasicInput!) { discountCodeBasicCreate(basicCodeDiscount: $input) "
              "{ codeDiscountNode { id } userErrors { field message } } }")
AUTO_BASIC = ("mutation CreateAutomatic($input: DiscountAutomaticBasicInput!) { discountAutomaticBasicCreate("
              "automaticBasicDiscount: $input) { automaticDiscountNode { id } userErrors { field message } } }")
AUTO_BXGY = ("mutation CreateBxgy($input: DiscountAutomaticBxgyInput!) { discountAutomaticBxgyCreate("
             "automaticBxgyDiscount: $input) { automaticDiscountNode { id } userErrors { field message } } }")
AUTO_APP = ("mutation CreateFunctionDiscount($input: DiscountAutomaticAppInput!) { discountAutomaticAppCreate("
            "automaticAppDiscount: $input) { automaticAppDiscount { title } userErrors { field message } } }")
BUNDLE = ("mutation CreateBundle($input: ProductBundleCreateInput!) { productBundleCreate(input: $input) "
          "{ productBundleOperation { id } userErrors { field message } } }")
LOOKUP = "query VariantsBySku($q: String!) { productVariants(first: 250, query: $q) { nodes { id sku product { id } } } }"
INPUT_TYPE = {CODE_BASIC: "DiscountCodeBasicInput", AUTO_BASIC: "DiscountAutomaticBasicInput",
              AUTO_BXGY: "DiscountAutomaticBxgyInput", AUTO_APP: "DiscountAutomaticAppInput", BUNDLE: "ProductBundleCreateInput"}


def check_fields(value, type_name, path="input"):
    """Problems with a payload against SCHEMA: unknown fields, and more than one choice in a oneOf type."""
    problems = []
    if isinstance(value, list):
        for i, v in enumerate(value):
            problems += check_fields(v, type_name, f"{path}[{i}]")
        return problems
    fields = SCHEMA[type_name]
    if not isinstance(value, dict):
        return [f"{path}: expected an object of {type_name}"]
    if type_name in ONE_OF and len(value) != 1:
        problems.append(f"{path}: {type_name} takes exactly one field")
    for key, inner in value.items():
        if key not in fields:
            problems.append(f"{path}.{key}: not a field of {type_name}")
        elif fields[key]:
            problems += check_fields(inner, fields[key], f"{path}.{key}")
    return problems


# --- turning our rules into Shopify's -----------------------------------------------------------------
class Ids:
    """Store IDs for our SKUs and categories, or loud placeholders that Shopify would refuse."""

    def __init__(self, data=None):
        self.data, self.missing = data or {}, set()

    def get(self, kind, key):
        found = self.data.get(kind, {}).get(key)
        if not found:
            self.missing.add(f"{kind}:{key}")
            return f"REPLACE-{kind}-{key}"
        return found


def money(paise):
    return f"{paise / 100:.2f}"


def iso_or_now(value, now):
    return value or now


def items_for(applies_kind, value, ids, bundle_skus=()):
    if applies_kind == "all":
        return {"all": True}
    if applies_kind == "category":
        return {"collections": {"add": [ids.get("collections", value)]}}
    if applies_kind == "bundles":
        return {"products": {"productsToAdd": [ids.get("products", sku) for sku in bundle_skus]}}
    return {"products": {"productVariantsToAdd": [ids.get("variants", sku) for sku in value.split(",")]}}


def coupon_step(c, ids, now, bundle_skus):
    """A coupon row → discountCodeBasicCreate, with notes on what Shopify cannot copy exactly."""
    notes = []
    value = ({"percentage": c["value"] / 10_000} if c["kind"] == "percent"
             else {"discountAmount": {"amount": money(c["value"]), "appliesOnEachItem": False}})
    data = {"title": c["code"], "code": c["code"], "startsAt": iso_or_now(c["starts_at"], now), "context": {"all": "ALL"},
            "customerGets": {"value": value, "items": items_for(c["applies_kind"], c["applies_value"], ids, bundle_skus)},
            "combinesWith": {"productDiscounts": bool(c["combinable"]), "orderDiscounts": False, "shippingDiscounts": True},
            "appliesOncePerCustomer": c["per_customer"] == 1}
    if c["ends_at"]:
        data["endsAt"] = c["ends_at"]
    if c["order_above"]:
        data["minimumRequirement"] = {"subtotal": {"greaterThanOrEqualToSubtotal": money(c["order_above"] + 1)}}
        notes.append("Our rule is 'above ₹X'; Shopify's is 'at least', so the minimum is set 1 paisa higher.")
    if c["max_uses"] is not None:
        data["usageLimit"] = max(0, c["max_uses"] - c["used_count"])
        if c["used_count"]:
            notes.append(f"{c['used_count']} uses already made here: the store's limit is the uses left.")
    if c["max_discount"] is not None:
        notes.append(f"Cap of {money(c['max_discount'])} not supported by Shopify's percentage discounts: "
                     "keep it with a Discount Function, or accept no cap.")
    if c["per_customer"] not in (None, 1):
        notes.append("Shopify allows once per customer or unlimited; other limits need a Function.")
    if not c["combinable"]:
        notes.append("Does not combine with product discounts. Shopify picks between discounts that do not combine; "
                     "this engine also tries the coupon on only some items (see SHOPIFY.md).")
    return {"what": f"Coupon {c['code']}", "mutation": CODE_BASIC, "variables": {"input": data}, "notes": notes}


def offer_step(o, ids, now):
    """An automatic offer → a native automatic discount, or a Function config when there is none."""
    target = ({"collections": {"add": [ids.get("collections", o["category"])]}} if o["category"]
              else {"products": {"productVariantsToAdd": [ids.get("variants", s) for s in o["skus"]]}})
    base = {"title": o["label"], "startsAt": iso_or_now(o["starts_at"], now), "context": {"all": "ALL"},
            "combinesWith": {"productDiscounts": False, "orderDiscounts": True, "shippingDiscounts": True}}
    if o["ends_at"]:
        base["endsAt"] = o["ends_at"]
    if o["kind"] == "bxgy":
        data = {**base, "customerBuys": {"items": target, "value": {"quantity": str(o["buy"])}},
                "customerGets": {"items": target, "value": {"discountOnQuantity": {"quantity": str(o["get"]),
                                                                                   "effect": {"percentage": 1.0}}}}}
        return {"what": f"Offer {o['id']}", "mutation": AUTO_BXGY, "variables": {"input": data},
                "notes": ["Shopify gives the 'get' items free; which units count is Shopify's choice."]}
    if o["kind"] == "percent":
        data = {**base, "customerGets": {"items": target, "value": {"percentage": o["basis_points"] / 10_000}}}
        return {"what": f"Offer {o['id']}", "mutation": AUTO_BASIC, "variables": {"input": data}, "notes": []}
    return None  # mix and match: no native type


def function_step(mixes, packages, ids, now):
    """What Shopify's own discount types cannot do, for one Discount Function: mix and match, and
    auto-bundling (separate items get the package price). Its config travels as a metafield."""
    config = {
        "mix": [{"id": o["id"], "label": o["label"], "size": o["size"], "price": money(o["price_paise"]),
                 "variants": [ids.get("variants", s) for s in o["skus"]], "startsAt": o["starts_at"], "endsAt": o["ends_at"]}
                for o in mixes],
        "packages": [{"sku": p["sku"], "label": f"Package price: {p['name']}", "price": money(p["price"]),
                      "parts": [{"variant": ids.get("variants", s), "quantity": q} for s, q in p["parts"]]} for p in packages],
        "rule": "each unit gets at most one offer; choose the mix with the largest saving (cart/shop/deals.py)",
    }
    data = {"title": "Daily Brew: mix and match and package prices", "functionHandle": "daily-brew-deals",
            "discountClasses": ["PRODUCT"], "startsAt": now, "context": {"all": "ALL"},
            "combinesWith": {"productDiscounts": False, "orderDiscounts": True, "shippingDiscounts": True},
            "metafields": [{"namespace": "daily-brew", "key": "config", "type": "json", "value": json.dumps(config)}]}
    return {"what": "Discount Function config", "mutation": AUTO_APP, "variables": {"input": data},
            "notes": ["Needs a Discount Function deployed with Shopify CLI under the handle daily-brew-deals; "
                      "its logic is cart/shop/deals.py. Not included or run here."]}


def bundle_step(p, ids):
    data = {"title": p["name"], "components": [{"productId": ids.get("products", s), "quantity": q, "optionSelections": []}
                                               for s, q in p["parts"]]}
    return {"what": f"Package {p['sku']}", "mutation": BUNDLE, "variables": {"input": data},
            "notes": [f"Then set the bundle product's price to {money(p['price'])} (productVariantsBulkUpdate) and its SKU "
                      f"to {p['sku']}. Shopify works out the bundle's stock from its components, as this shop does."]}


# --- reading the database ------------------------------------------------------------------------------
def plan(db, ids=None, everything=False, now=None):
    """The whole export: a lookup query, one step per rule, and a summary. everything=False leaves out
    the generated value packs and PROMO coupons of the big test catalog."""
    now = now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    ids = Ids(ids)
    conn = db.conn()
    parts = {}
    for r in conn.execute("SELECT bundle_sku, sku, qty FROM bundle_items ORDER BY bundle_sku, sku"):
        parts.setdefault(r["bundle_sku"], []).append((r["sku"], r["qty"]))
    packages = [{"sku": r["sku"], "name": r["name"], "price": r["price_paise"], "parts": parts.get(r["sku"], [])}
                for r in conn.execute("SELECT * FROM bundles WHERE active = 1 ORDER BY sku")
                if everything or r["rule"] != "VALUE"]
    offers = []
    for r in conn.execute("SELECT * FROM offers WHERE active = 1 AND (ends_at IS NULL OR ends_at >= ?) ORDER BY id", (now,)):
        skus = [s[0] for s in conn.execute("SELECT sku FROM offer_items WHERE offer_id = ? ORDER BY sku", (r["id"],))]
        if not everything:
            skus = [s for s in skus if conn.execute("SELECT featured FROM products WHERE sku = ?", (s,)).fetchone()[0]]
        offers.append({**dict(r), "skus": skus})
    coupons = [dict(r) for r in conn.execute("SELECT * FROM coupons WHERE active = 1 ORDER BY code")
               if everything or not r["code"].startswith("PROMO")]
    steps = [bundle_step(p, ids) for p in packages]
    steps += [s for s in (offer_step(o, ids, now) for o in offers) if s]
    steps += [coupon_step(c, ids, now, [p["sku"] for p in packages]) for c in coupons
              if not (c["ends_at"] and c["ends_at"] < now)]
    steps.append(function_step([o for o in offers if o["kind"] == "mix"], packages, ids, now))
    problems = [p for s in steps for p in check_fields(s["variables"]["input"], INPUT_TYPE[s["mutation"]], s["what"])]
    skus = sorted({s for p in packages for s, _ in p["parts"]} | {s for o in offers for s in o["skus"]})
    return {
        "lookup": {"query": LOOKUP, "variables": {"q": " OR ".join(f"sku:{s}" for s in skus)}},
        "steps": steps,
        "summary": {"steps": len(steps), "packages": len(packages), "schema_problems": problems,
                    "placeholders": sorted(ids.missing),
                    "left_out": "expired coupons and ended offers" + ("" if everything else ", value packs and PROMO coupons")},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("db")
    parser.add_argument("--ids", help="JSON file with the store's IDs (see the module notes)")
    parser.add_argument("--out", help="write here instead of printing")
    parser.add_argument("--all", action="store_true", help="include the big test catalog's value packs and PROMO coupons")
    args = parser.parse_args()
    from shop.db import Database
    ids = json.load(open(args.ids, encoding="utf-8")) if args.ids else None
    text = json.dumps(plan(Database(args.db), ids, args.all), indent=2, ensure_ascii=False)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        print(text)


if __name__ == "__main__":
    main()
