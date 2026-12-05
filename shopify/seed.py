"""Sets up the demo store's catalog: the core range and the gifts with pictures, stock and prices, a
collection per product type, the menu. The 10,000-product big range is loaded by shopify/big_range.py.
Safe to run again: products are matched by handle (the SKU in lower case) and updated in place.

    python shopify/seed.py
"""
import mimetypes
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from catalog import BIG_TYPES, OFFERS, SIZED, TYPES, USD_PER_INR, handle, products, skus  # noqa: E402
from store import run  # noqa: E402

IMAGES = Path(__file__).resolve().parent / "images"
# The Offers page in the menu: a collection of every core product that takes part in an offer (tag "Offer"),
# shown with the theme's collection.offers template (every offer by kind, then these products).
OFFER_TAG = "Offer"
OFFERS_COLLECTION = {"title": "Offers", "handle": "offers", "templateSuffix": "offers",
                     "descriptionHtml": "<p>Every Buy X Get Y offer in the store, and the products that take part. "
                                        "Free gifts are added to your cart by themselves.</p>",
                     "ruleSet": {"appliedDisjunctively": False,
                                 "rules": [{"column": "TAG", "relation": "EQUALS", "condition": OFFER_TAG}]}}


def money(inr, currency):
    """A price in the store's currency, as Shopify wants it ("540.00")."""
    if currency == "INR":
        return f"{inr:.2f}"
    return f"{max(0.99, round(inr * USD_PER_INR) - 0.01):.2f}"  # $6.99 style when the store is in USD


def upload(path):
    """Uploads a picture to Shopify's storage; returns the URL productSet can attach."""
    data = path.read_bytes()
    target = run("""mutation($input: [StagedUploadInput!]!) { stagedUploadsCreate(input: $input) {
        stagedTargets { url resourceUrl parameters { name value } } userErrors { field message } } }""",
                 {"input": [{"resource": "IMAGE", "filename": path.name, "mimeType": mimetypes.guess_type(path.name)[0],
                             "httpMethod": "POST", "fileSize": str(len(data))}]}, mutation=True)["stagedUploadsCreate"]["stagedTargets"][0]
    fields = {p["name"]: p["value"] for p in target["parameters"]}
    response = requests.post(target["url"], data=fields, files={"file": (path.name, data, "image/png")}, timeout=60)
    response.raise_for_status()
    return target["resourceUrl"]


def sized_input(currency, location):
    """catalog.SIZED as one product: a Size option and one variant per size, each with its own SKU and price.
    Its offers are per size (catalog.OFFERS, kind "pair")."""
    variants = [{"optionValues": [{"optionName": SIZED["option"], "name": size}], "sku": sku,
                 "price": f"{usd:.2f}" if currency != "INR" else f"{usd / USD_PER_INR:.2f}", "inventoryItem": {"tracked": True},
                 "inventoryQuantities": [{"locationId": location, "name": "available", "quantity": SIZED["stock"]}]}
                for sku, size, usd in SIZED["sizes"]]
    kind = TYPES[SIZED["category"]]
    return {"title": SIZED["title"], "handle": SIZED["handle"], "productType": kind, "vendor": "Daily Brew",
            "descriptionHtml": f"<p>{SIZED['description']}</p>", "status": "ACTIVE", "tags": [kind, OFFER_TAG],
            "productOptions": [{"name": SIZED["option"], "values": [{"name": size} for _, size, _ in SIZED["sizes"]]}],
            "variants": variants}


def existing_products():
    data = run("""query { products(first: 100, query: "tag_not:'Big range'") { nodes { id handle mediaCount { count } } } }""")
    return {p["handle"]: p for p in data["products"]["nodes"]}


def main():
    shop = run("""query { shop { currencyCode } locations(first: 1) { nodes { id } }
                  publications(first: 10) { nodes { id name } } }""")
    currency, location = shop["shop"]["currencyCode"], shop["locations"]["nodes"][0]["id"]
    online_store = next(p["id"] for p in shop["publications"]["nodes"] if p["name"] == "Online Store")
    have = existing_products()
    print(f"store currency {currency}; {len(have)} products already there")
    in_offers = {s for o in OFFERS for side in (o["buy"], o["get"]) for s in skus(side)}
    sized = sized_input(currency, location)
    if not have.get(SIZED["handle"], {}).get("mediaCount", {}).get("count"):
        sized["files"] = [{"originalSource": upload(IMAGES / f"{SIZED['handle']}.png"), "contentType": "IMAGE",
                           "alt": SIZED["title"]}]
    saved = run("""mutation($input: ProductSetInput!, $identifier: ProductSetIdentifiers) {
        productSet(input: $input, identifier: $identifier, synchronous: true) {
          product { id } userErrors { field message } } }""",
                {"input": sized, "identifier": {"handle": SIZED["handle"]}}, mutation=True)["productSet"]["product"]
    run("""mutation($id: ID!, $input: [PublicationInput!]!) { publishablePublish(id: $id, input: $input) {
        userErrors { field message } } }""", {"id": saved["id"], "input": [{"publicationId": online_store}]}, mutation=True)
    print("  ", SIZED["title"], ", ".join(f"{size} {v['price']}" for (_, size, _), v in zip(SIZED["sizes"], sized["variants"])))
    if "--sized-only" in sys.argv:
        return
    for p in products():
        if p.get("product"):  # a size of SIZED: saved above, as one product
            continue
        h = handle(p["sku"])
        variant = {"optionValues": [{"optionName": "Title", "name": "Default Title"}], "sku": p["sku"],
                   "price": money(p["price_inr"], currency), "inventoryItem": {"tracked": True},
                   "inventoryQuantities": [{"locationId": location, "name": "available", "quantity": p["stock"]}]}
        if p["compare_inr"] > p["price_inr"]:
            variant["compareAtPrice"] = money(p["compare_inr"], currency)
        product = {"title": p["title"], "handle": h, "productType": p["type"], "vendor": "Daily Brew",
                   "descriptionHtml": f"<p>{p['description']}</p>", "status": "ACTIVE",
                   "tags": [p["type"]] + ([OFFER_TAG] if p["sku"] in in_offers else []),
                   "productOptions": [{"name": "Title", "values": [{"name": "Default Title"}]}], "variants": [variant]}
        if not have.get(h, {}).get("mediaCount", {}).get("count"):
            product["files"] = [{"originalSource": upload(IMAGES / f"{h}.png"), "contentType": "IMAGE", "alt": p["title"]}]
        saved = run("""mutation($input: ProductSetInput!, $identifier: ProductSetIdentifiers) {
            productSet(input: $input, identifier: $identifier, synchronous: true) {
              product { id } userErrors { field message } } }""",
                    {"input": product, "identifier": {"handle": h}}, mutation=True)["productSet"]["product"]
        run("""mutation($id: ID!, $input: [PublicationInput!]!) { publishablePublish(id: $id, input: $input) {
            userErrors { field message } } }""", {"id": saved["id"], "input": [{"publicationId": online_store}]}, mutation=True)
        print("  ", p["sku"], variant["price"], currency)
    collections(online_store)
    menu()


def collections(online_store):
    have = {c["title"]: c["id"] for c in run("""query { collections(first: 50) { nodes { id title } } }""")["collections"]["nodes"]}
    for title in list(TYPES.values()) + list(BIG_TYPES.values()):
        if title not in have:
            created = run("""mutation($input: CollectionInput!) { collectionCreate(input: $input) {
                collection { id } userErrors { field message } } }""",
                          {"input": {"title": title, "ruleSet": {"appliedDisjunctively": False, "rules": [
                              {"column": "TYPE", "relation": "EQUALS", "condition": title}]}}}, mutation=True)
            have[title] = created["collectionCreate"]["collection"]["id"]
        run("""mutation($id: ID!, $input: [PublicationInput!]!) { publishablePublish(id: $id, input: $input) {
            userErrors { field message } } }""", {"id": have[title], "input": [{"publicationId": online_store}]}, mutation=True)
    offers = OFFERS_COLLECTION
    if offers["title"] in have:
        run("""mutation($input: CollectionInput!) { collectionUpdate(input: $input) { collection { id }
            userErrors { field message } } }""", {"input": {**offers, "id": have[offers["title"]]}}, mutation=True)
    else:
        have[offers["title"]] = run("""mutation($input: CollectionInput!) { collectionCreate(input: $input) {
            collection { id } userErrors { field message } } }""", {"input": offers}, mutation=True)["collectionCreate"]["collection"]["id"]
    run("""mutation($id: ID!, $input: [PublicationInput!]!) { publishablePublish(id: $id, input: $input) {
        userErrors { field message } } }""", {"id": have[offers["title"]], "input": [{"publicationId": online_store}]}, mutation=True)
    print("collections:", ", ".join(list(TYPES.values()) + list(BIG_TYPES.values()) + [offers["title"]]))


def menu():
    menus = run("""query { menus(first: 10) { nodes { id handle title } } }""")["menus"]["nodes"]
    main = next((m for m in menus if m["handle"] == "main-menu"), None)
    if not main:
        return print("no main menu found; left as it is")
    collections = {c["title"]: c["id"] for c in run("""query { collections(first: 50) { nodes { id title } } }""")["collections"]["nodes"]}
    items = [{"title": "Home", "type": "FRONTPAGE", "url": "/"}]
    if OFFERS_COLLECTION["title"] in collections:
        items.append({"title": "Offers", "type": "COLLECTION", "resourceId": collections[OFFERS_COLLECTION["title"]]})
    items += [{"title": t, "type": "COLLECTION", "resourceId": collections[t]} for t in TYPES.values() if t in collections]
    items += [{"title": "Big range", "type": "CATALOG", "url": "/collections/all", "items": [
        {"title": t, "type": "COLLECTION", "resourceId": collections[t]} for t in BIG_TYPES.values() if t in collections]}]
    items += [{"title": "All products", "type": "CATALOG", "url": "/collections/all"}]
    run("""mutation($id: ID!, $title: String!, $items: [MenuItemUpdateInput!]!) { menuUpdate(id: $id, title: $title, items: $items) {
        menu { id } userErrors { field message } } }""", {"id": main["id"], "title": main["title"], "items": items}, mutation=True)
    print("main menu:", ", ".join(i["title"] for i in items))


if __name__ == "__main__":
    main()
