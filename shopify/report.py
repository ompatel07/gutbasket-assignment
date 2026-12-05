"""Writes the offers table and the results block of shopify/README.md from shopify/results/*.json, so no
number in the README is typed by hand. Run after the checks:

    python shopify/report.py
"""
import gzip
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from catalog import OFFERS, big_range, products  # noqa: E402
from theme import cart_script  # noqa: E402

README = HERE / "README.md"
RESULTS = HERE / "results"


def load(name):
    path = RESULTS / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def between(text, name, body):
    start, end = f"<!-- {name}:start -->", f"<!-- {name}:end -->"
    if text.count(start) != 1 or text.count(end) != 1:
        sys.exit(f"README.md needs one {start} and one {end}")
    head, rest = text.split(start)
    _, tail = rest.split(end)
    return f"{head}{start}\n{body}\n{end}{tail}"


def offers_table():
    rows = ["| # | Offer | How the drawer handles it | Per order |", "|---|---|---|---|"]
    how = {("gift", 100): "free item added by itself", ("gift", 50): "one-tap half-price button",
           ("same", 100): "free unit added by itself, a copy of the cheapest",
           ("pair", 50): "every 2nd unit of the same size half price, with an Add 1 more button"}
    for n, o in enumerate(OFFERS, 1):
        on = "a product type" if isinstance(o["buy"], dict) else "named products"
        rows.append(f"| {n} | {o['title']} | {how[(o['kind'], o['get_percent'])]} ({on}) | {o['limit'] or 'no limit'} |")
    return "\n".join(rows)


def results_block():
    out = []
    script = cart_script().encode("utf-8")
    out.append(f"- **Script:** one file, {len(script) / 1024:.1f} KB, {len(gzip.compress(script)) / 1024:.1f} KB "
               "compressed, no libraries, loaded as a module (it never blocks the page).")
    data = (HERE / "theme" / "snippets" / "bxgy-data.liquid").read_text(encoding="utf-8")
    offers_json = data[data.index('{"offers": '):data.index(',\n"cart"')].encode("utf-8")
    out.append(f"- **Offer data on every page:** {len(offers_json) / 1024:.1f} KB, "
               f"{len(gzip.compress(offers_json)) / 1024:.1f} KB compressed, plus a few bytes per cart line.")
    instant = data[data.index('"instant": '):data.index('"coupons"')]
    items = instant[instant.index('"products": ') + len('"products": '):instant.rindex("}{%- else")]
    if items != "{}":
        listed = items.encode("utf-8")
        count = len(json.loads(items))
        out.append(f"- **Data for drawing an Add at once, on every page:** {len(listed) / 1024:.1f} KB for the "
                   f"{count} items a drawer button or a free gift can add "
                   f"({len(gzip.compress(listed)) / 1024:.1f} KB compressed), plus the shop's money formats, its words "
                   "for the cart and 3 of Horizon's icons, written by Liquid.")
    big = load("big_range.json")
    if big and "products_kept" in big:  # after big_range.py --trim
        out.append(f"- **Catalogue:** {len(products())} core products and gifts, plus {big['products_kept']:,} big-range "
                   f"products, {big['published']:,} of them published. The first load had 10,000; "
                   f"`big_range.py --trim 1000` deleted {big['products_deleted']:,} in one bulk run "
                   f"({big['seconds_to_delete'] // 60} min, {big['delete_errors']} errors).")
    elif big:
        publish_time = (f", {big['seconds_to_publish'] // 60} min to publish" if big.get("seconds_to_publish") is not None
                        else f"; publishing {big['publishing']}" if big.get("publishing") else "")
        errors = big["product_errors"] + (big.get("publish_errors") or 0)
        out.append(f"- **Catalogue:** {len(products())} core products and gifts, plus {big['products_saved']:,} of "
                   f"{len(big_range()):,} big-range products saved and {big['published']:,} published, "
                   f"{errors} errors (bulk run: {big['seconds_to_save'] // 60} min to save{publish_time}).")
    soak = load("soak.json")
    if soak:
        q = soak["queue_requests"]
        out.append(f"- **Fast shoppers, simulated** (`node shopify/tests/soak.mjs {soak['shoppers']}`): {soak['shoppers']:,} "
                   f"shoppers, {soak['shopper_requests']:,} cart requests, many of them overlapping on purpose, against "
                   f"the store's {soak['gift_offers']} offers (free gifts, half price, and buy N get M free, whose free "
                   f"unit must be a copy of the shopper's cheapest item). Shoppers left with a wrong free "
                   f"item: **{soak['shoppers_with_a_wrong_free_item']}**. Requests the drawer added in this rough test: "
                   f"{soak['queue_requests_per_shopper_request']} per shopper request ({q['add']:,} adds, {q['update']:,} "
                   f"updates, {q['reread']:,} re-reads after overlaps); a calm shopper causes one only when a free item changes.")
        d = soak["decide_microseconds"]
        out.append(f"- **Time to decide** what free items a cart needs: {d['10 lines']} µs for 10 lines, "
                   f"{d['50 lines']} µs for 50, {d['100 lines']} µs for 100 (all {soak['gift_offers']} offers, Node {soak['node']}).")
    guard = load("guard_check.json")
    if guard:
        out.append(f"- **The re-read rule is needed** (`node shopify/tests/guard_check.mjs`): of the same {guard['shoppers']:,} "
                   f"simulated shoppers, {guard['wrong_without_the_rule']} ended with a wrong free item when the queue "
                   f"always trusted the cart a change brought back; {guard['wrong_with_the_rule']} with the rule.")
    offers = load("offers_check.json")
    if offers:
        drawer_carts = [r for r in offers["results"] if r["check"].startswith("drawer cart")]
        coupons = [r for r in offers["results"] if r["check"].startswith("coupon ")]
        out.append(f"- **Offers in Shopify's own discount engine** (`python shopify/check_offers.py`): "
                   f"**{offers['passed']} of {offers['checks']}** checks passed: each of the {len(OFFERS)} offers on its "
                   "own, the free item alone (stays full price), per-order limits, one cart that earns every offer at "
                   f"once, and {len(drawer_carts)} random carts built by the drawer's own rules "
                   f"({sum(r.get('free_lines', 0) for r in drawer_carts)} free lines worth "
                   f"${sum(r.get('free_items_worth', 0) for r in drawer_carts):,.2f}), each priced by Shopify without "
                   "and with the free items: the free items must add $0 to the bill.")
        if coupons:
            out.append(f"  {len(coupons)} more check coupon minimums: Shopify counts the spend after the free items, "
                       "and refused or applied each coupon just as the drawer's spend-more line said.")
        failed = [r["check"] for r in offers["results"] if not r["ok"]]
        if failed:
            out.append("  Failed: " + "; ".join(failed))
    drawer = load("drawer_check.json")
    if drawer:
        out.append(f"- **Browser scenarios on the store** (`python shopify/check_drawer.py`): {drawer['passed']} of "
                   f"{drawer['total']} passed on {drawer['date']}.")
    return "\n".join(out)


def main():
    text = README.read_text(encoding="utf-8")
    text = between(text, "offers", offers_table())
    text = between(text, "results", results_block())
    README.write_text(text, encoding="utf-8", newline="\n")
    print(results_block())


if __name__ == "__main__":
    main()
