"""Loads the big range: 10,000 generated products (catalog.big_range) through Shopify bulk operations, so
the store runs with a large catalogue. One bulk run creates or updates the products, a second publishes
them to the Online Store. Products are matched by handle, so running it again updates them in place.

    python shopify/big_range.py               # all 10,000
    python shopify/big_range.py --size 20     # a quick trial with the first 20
    python shopify/big_range.py --count       # write results/big_range.json from what the store holds

Each type shares one picture (shopify/images/range-<type>.png), uploaded once and attached by id.
Results of each bulk run are kept in shopify/results/ for review.
"""
import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from catalog import BIG_TYPES, big_range, handle  # noqa: E402
from pictures import range_picture  # noqa: E402
from seed import money, upload  # noqa: E402
from store import SHOPIFY, STORE, run  # noqa: E402

RESULTS = HERE / "results"
PRODUCT_SET = """mutation call($input: ProductSetInput!, $identifier: ProductSetIdentifiers) {
  productSet(input: $input, identifier: $identifier, synchronous: true) {
    product { id handle } userErrors { field message } } }"""
PUBLISH = """mutation call($id: ID!, $input: [PublicationInput!]!) {
  publishablePublish(id: $id, input: $input) { userErrors { field message } } }"""


def picture_ids():
    """{prefix: MediaImage id} for the 4 shared pictures, uploading the ones the store does not have."""
    ids = {}
    for prefix in BIG_TYPES:
        path = range_picture(prefix)
        found = run("""query($q: String!) { files(first: 5, query: $q) { nodes { id fileStatus ... on MediaImage {
            image { url } } } } }""", {"q": f"filename:{path.stem}"})["files"]["nodes"]
        ready = [f for f in found if f["fileStatus"] == "READY"]
        if ready:
            ids[prefix] = ready[0]["id"]
            continue
        made = run("""mutation($files: [FileCreateInput!]!) { fileCreate(files: $files) { files { id } userErrors { field message } } }""",
                   {"files": [{"originalSource": upload(path), "contentType": "IMAGE", "alt": BIG_TYPES[prefix]}]},
                   mutation=True)["fileCreate"]["files"][0]["id"]
        for _ in range(30):  # wait until Shopify has processed the picture
            status = run("""query($id: ID!) { node(id: $id) { ... on MediaImage { fileStatus } } }""", {"id": made})["node"]["fileStatus"]
            if status == "READY":
                break
            time.sleep(2)
        ids[prefix] = made
    return ids


def product_line(p, currency, location, pictures):
    variant = {"optionValues": [{"optionName": "Title", "name": "Default Title"}], "sku": p["sku"],
               "price": money(p["price_inr"], currency), "inventoryItem": {"tracked": True},
               "inventoryQuantities": [{"locationId": location, "name": "available", "quantity": p["stock"]}]}
    product = {"title": p["title"], "handle": handle(p["sku"]), "productType": p["type"], "vendor": "Daily Brew",
               "descriptionHtml": f"<p>{p['description']}</p>", "status": "ACTIVE", "tags": [p["type"], "Big range"],
               "productOptions": [{"name": "Title", "values": [{"name": "Default Title"}]}], "variants": [variant],
               "files": [{"id": pictures[p["sku"].split("-")[0]]}]}
    return {"input": product, "identifier": {"handle": handle(p["sku"])}}


def bulk(name, mutation, lines):
    """Runs one bulk mutation and waits for it. Returns the result lines."""
    RESULTS.mkdir(exist_ok=True)
    query_file, variable_file, output_file = (RESULTS / f"{name}.graphql", RESULTS / f"{name}.input.jsonl",
                                              RESULTS / f"{name}.output.jsonl")
    query_file.write_text(mutation, encoding="utf-8")
    with open(variable_file, "w", encoding="utf-8", newline="\n") as f:
        for line in lines:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
    started = time.perf_counter()
    done = subprocess.run([SHOPIFY, "store", "bulk", "execute", "--store", STORE, "--query-file", str(query_file),
                           "--variable-file", str(variable_file), "--allow-mutations", "--watch",
                           "--output-file", str(output_file), "--no-color", "--no-input"],
                          capture_output=True, text=True, encoding="utf-8")
    seconds = time.perf_counter() - started
    if done.returncode != 0 or not output_file.exists():
        sys.exit(f"{name}: bulk run failed\n{(done.stdout + done.stderr)[-1500:]}")
    results = [json.loads(line) for line in output_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    print(f"{name}: {len(lines)} sent, {len(results)} answers in {seconds:.0f} s")
    return results, seconds


def errors_in(results):
    out = []
    for r in results:
        for value in (r.get("data") or {}).values():
            if isinstance(value, dict) and value.get("userErrors"):
                out.append(value["userErrors"])
        if r.get("errors"):
            out.append(r["errors"])
    return out


def count(query):
    return run("""query($q: String!) { productsCount(query: $q, limit: null) { count } }""", {"q": query})["productsCount"]["count"]


def recount():
    """Writes big_range.json from what the store holds now, for when a run was stopped part way (the
    publishing run of the full 10,000 was cancelled once enough were live). The time to save comes from
    the run's log, the errors from its saved answers."""
    saved_answers = RESULTS / "big_range_products.output.jsonl"
    answers = [json.loads(line) for line in saved_answers.read_text(encoding="utf-8").splitlines() if line.strip()]
    log = (RESULTS / "big_range.log").read_text(encoding="utf-8", errors="replace") if (RESULTS / "big_range.log").exists() else ""
    timed = re.search(r"big_range_products: \d+ sent, \d+ answers in (\d+) s", log)
    tag = "tag:'Big range'"
    summary = {"products_sent": len(answers), "products_saved": count(tag), "product_errors": len(errors_in(answers)),
               "published": count(f"{tag} AND published_status:published"), "publish_errors": None,
               "seconds_to_save": int(timed.group(1)) if timed else None, "seconds_to_publish": None,
               "publishing": "stopped by hand once most products were live; the rest stay saved but hidden",
               "by_type": {t: count(f"{tag} AND product_type:'{t}'") for t in BIG_TYPES.values()}}
    (RESULTS / "big_range.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--size", type=int, default=None, help="only the first N products (a trial)")
    parser.add_argument("--count", action="store_true", help="only count what the store holds now")
    args = parser.parse_args()
    if args.count:
        return recount()
    shop = run("""query { shop { currencyCode } locations(first: 1) { nodes { id } }
                  publications(first: 10) { nodes { id name } } }""")
    currency, location = shop["shop"]["currencyCode"], shop["locations"]["nodes"][0]["id"]
    online_store = next(p["id"] for p in shop["publications"]["nodes"] if p["name"] == "Online Store")
    items = big_range()[: args.size] if args.size else big_range()
    pictures = picture_ids()
    print(f"{len(items)} products, store currency {currency}, pictures ready")

    made, seconds_made = bulk("big_range_products", PRODUCT_SET, [product_line(p, currency, location, pictures) for p in items])
    problems = errors_in(made)
    ids = [r["data"]["productSet"]["product"]["id"] for r in made
           if ((r.get("data") or {}).get("productSet") or {}).get("product")]
    print(f"  {len(ids)} products saved, {len(problems)} with errors", *(json.dumps(p)[:200] for p in problems[:5]), sep="\n  ")

    published, seconds_published = bulk("big_range_publish", PUBLISH,
                                        [{"id": i, "input": [{"publicationId": online_store}]} for i in ids])
    publish_problems = errors_in(published)
    print(f"  {len(published) - len(publish_problems)} published, {len(publish_problems)} with errors")
    summary = {"products_sent": len(items), "products_saved": len(ids), "product_errors": len(problems),
               "published": len(published) - len(publish_problems), "publish_errors": len(publish_problems),
               "seconds_to_save": round(seconds_made), "seconds_to_publish": round(seconds_published),
               "by_type": {t: sum(p["type"] == t for p in items) for t in BIG_TYPES.values()}}
    (RESULTS / "big_range.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
