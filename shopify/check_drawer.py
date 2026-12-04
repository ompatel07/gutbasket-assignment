"""Checks the Buy X Get Y cart drawer on the real store, in Chrome (Playwright, a development tool only).

    python shopify/check_drawer.py                 # the optimised theme (preview)
    python shopify/check_drawer.py --theme <id>    # another theme, for example the original Horizon

Each scenario starts from an empty cart, acts like a shopper, then reads the cart back from Shopify
(/cart.js) so the check is on what Shopify will charge, not only on what the page shows.

It logs in through the storefront password page like a person. If Shopify answers that page with its
"Verifying your connection" check (it does after many scripted visits), the run stops there: run the
same steps by hand instead (README.md, "Try it"). The check is not worked around.
Writes shopify/results/drawer_check.json.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

STORE = "https://daily-brew-demo.myshopify.com"
HERE = Path(__file__).resolve().parent


def password():
    if os.environ.get("SHOPIFY_STOREFRONT_PASSWORD"):
        return os.environ["SHOPIFY_STOREFRONT_PASSWORD"]
    for line in (HERE.parent / ".env").read_text(encoding="utf-8").splitlines():
        if line.startswith("SHOPIFY_STOREFRONT_PASSWORD="):
            return line.split("=", 1)[1].strip()
    sys.exit("Set SHOPIFY_STOREFRONT_PASSWORD in .env")


class Shopper:
    def __init__(self, page, theme):
        self.page, self.theme, self.requests, self.errors = page, theme, [], []
        page.on("request", lambda r: self.requests.append((time.perf_counter(), r.method, r.url))
                if "/cart/" in r.url or r.url.endswith(("/cart.js", "/cart.json")) else None)
        page.on("pageerror", lambda e: self.errors.append(str(e)[:200]))

    def url(self, path):
        return f"{STORE}{path}{'&' if '?' in path else '?'}preview_theme_id={self.theme}"

    def login(self):
        self.page.goto(STORE + "/password")
        self.page.fill("input[type=password]", password())
        self.page.keyboard.press("Enter")
        self.page.wait_for_url(lambda url: "/password" not in url, timeout=20_000)  # the store cookie is set

    def empty_cart(self):
        """No lines, and no offers declined by an earlier scenario (that choice is a cart attribute)."""
        self.page.goto(self.url("/"), wait_until="domcontentloaded")
        self.page.evaluate("""fetch('/cart/clear.js', {method: 'POST'}).then(() => fetch('/cart/update.js', {method: 'POST',
            headers: {'Content-Type': 'application/json'}, body: JSON.stringify({attributes: {_bxgy_declined: ''}})}))""")
        self.page.wait_for_timeout(300)

    def add(self, handle, quantity=1):
        """Opens the product page and presses Add to cart, like a shopper. Returns the seconds it took."""
        self.page.goto(self.url(f"/products/{handle}"), wait_until="domcontentloaded")
        self.page.locator("button[name=add]").first.wait_for()
        if quantity > 1:
            self.page.locator("product-form-component input[name=quantity], input[name=quantity]").first.fill(str(quantity))
        started = time.perf_counter()
        self.page.locator("button[name=add]").first.click()
        return started

    def cart(self):
        return self.page.evaluate("fetch('/cart.js').then(r => r.json())")

    def lines(self):
        return [{"sku": i["sku"], "qty": i["quantity"], "gift": i["properties"].get("_bxgy_gift"),
                 "paid": i["final_line_price"], "offers": [d["discount_application"]["title"]
                                                           for d in i.get("line_level_discount_allocations", [])]}
                for i in self.cart()["items"]]

    def settle(self, ms=2500):
        """Waits for the theme and the free-item helper to finish."""
        self.page.wait_for_timeout(ms)

    def open_drawer(self):
        self.page.locator("cart-icon, header [aria-label*='Cart'], header a[href$='/cart']").first.click()
        self.page.locator("#cart-drawer[open], #cart-drawer dialog[open]").first.wait_for(timeout=10_000)
        self.page.wait_for_timeout(500)
        return self.page.locator("#cart-drawer").inner_text()

    def drawer_plus(self, sku_text, times=1):
        """Taps + on a drawer line as fast as Playwright can."""
        row = self.page.locator("#cart-drawer .cart-items__table-row", has_text=sku_text).first
        plus = row.locator("button[name=plus], button[aria-label*='ncrease']").first
        for _ in range(times):
            plus.click()


def lot_handles():
    """Two in-stock single-origin lots from the big range (asks the store, through the Shopify CLI)."""
    sys.path.insert(0, str(HERE))
    from store import run
    data = run("""query { products(first: 2, query: "product_type:'Single-origin lots' AND inventory_total:>50") {
        nodes { handle } } }""")
    return [p["handle"] for p in data["products"]["nodes"]]


def scenario(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  [{detail}]"), flush=True)
    return ok


def run(theme):
    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        s = Shopper(page, theme)
        s.login()

        s.empty_cart()
        s.add("gr-frp-350")
        s.settle()
        lines = s.lines()
        free = {l["sku"]: l for l in lines if l["gift"]}
        results.append(scenario("French Press: the free mug is added by itself, at 0",
                                set(free) == {"AC-MUG-350"} and all(l["paid"] == 0 for l in free.values()),
                                json.dumps(lines)))
        drawer = s.open_drawer()
        results.append(scenario("the drawer shows the offers as done and labels the free items",
                                "added for you" in drawer and "Free with your order" in drawer, drawer[:300]))
        locked = page.evaluate("""[...document.querySelectorAll('#cart-drawer .cart-items__table-row')]
            .filter(r => r.textContent.includes('Free with your order'))
            .map(r => [...r.querySelectorAll('.cart-items__quantity button:not(.cart-items__remove)')]
                 .every(b => b.disabled || b.hidden || b.closest('[inert]') !== null))""")
        results.append(scenario("the free item's quantity is locked", locked and all(locked), str(locked)))
        removes = page.evaluate("""[...document.querySelectorAll('#cart-drawer .cart-items__table-row')]
            .map(r => { const b = r.querySelector('.cart-items__remove'); return !!b && !b.hidden && b.offsetWidth > 0
                        && b.textContent.trim().length > 0 && b.closest('[inert]') === null; })""")
        results.append(scenario("every line, the free one too, has a visible Remove button with the word on it",
                                len(removes) == 2 and all(removes), str(removes)))
        has_all_link = page.locator("#cart-drawer a.bxgy-panel__all[href='/collections/offers']").count() == 1
        results.append(scenario("the drawer's offers panel links to the Offers page", has_all_link))

        # Remove on the free mug: it goes and stays out (the choice is kept in the cart); "Add it back" returns it.
        page.locator("#cart-drawer [data-bxgy-decline='press-mug']").click()
        s.settle(3500)
        declined = s.cart().get("attributes", {}).get("_bxgy_declined")
        results.append(scenario("Remove on the free mug takes it out and remembers the choice",
                                not any(l["gift"] for l in s.lines()) and declined == "press-mug", json.dumps(s.lines())))
        drawer = page.locator("#cart-drawer").inner_text()
        results.append(scenario("the panel says the mug was removed, with Add it back", "You removed the free" in drawer))
        page.locator("#cart-drawer [data-bxgy-undecline='press-mug']").click()
        s.settle(4000)
        results.append(scenario("Add it back puts the free mug in again",
                                [l["sku"] for l in s.lines() if l["gift"]] == ["AC-MUG-350"], json.dumps(s.lines())))

        # Removing the French Press must take the free mug away too.
        page.locator("#cart-drawer .cart-items__table-row", has_text="French Press").locator(".cart-items__remove").click()
        s.settle(3500)
        lines = s.lines()
        results.append(scenario("removing the French Press removes the free mug", lines == [], json.dumps(lines)))

        # An offer on a whole product type: any 2 of the 3,736 single-origin lots earn a free scoop.
        s.empty_cart()
        first, second = lot_handles()
        s.add(first)
        s.settle(1500)
        s.add(second)
        s.settle()
        scoop = [l for l in s.lines() if l["gift"] == "lots-2-scoop"]
        results.append(scenario("2 different single-origin lots: the free scoop is added (an offer on a product type)",
                                scoop and scoop[0]["paid"] == 0, json.dumps(s.lines())))

        # Buy 2 jars, get 1 free: the free third jar is added by itself, a copy of the jar bought.
        s.empty_cart()
        s.add("in-100", 2)
        s.settle()
        lines = s.lines()
        copy = [l for l in lines if l["gift"] == "jars-b2g1"]
        results.append(scenario("2 instant jars: a free third jar is added by itself, at 0",
                                len(copy) == 1 and copy[0]["sku"] == "IN-100" and copy[0]["qty"] == 1
                                and copy[0]["paid"] == 0, json.dumps(lines)))
        s.add("in-100")
        s.settle()
        lines = s.lines()
        own = sum(l["qty"] for l in lines if l["sku"] == "IN-100" and not l["gift"])
        results.append(scenario("a 3rd jar bought: the copy goes, Shopify makes one of the 3 free", own == 3
                                and not any(l["gift"] for l in lines) and any(l["offers"] for l in lines), json.dumps(lines)))

        s.empty_cart()
        s.add("gr-moka-3")
        s.settle()
        drawer = s.open_drawer()
        has_button = page.locator("#cart-drawer [data-bxgy-add]").count() == 1
        results.append(scenario("moka pot: half-price beans are offered with a button, not added", has_button
                                and not any(l["sku"] == "BN-ESP-250" for l in s.lines()), drawer[:300]))
        if has_button:
            page.locator("#cart-drawer [data-bxgy-add]").click()
            s.settle()
            beans = [l for l in s.lines() if l["sku"] == "BN-ESP-250"]
            results.append(scenario("one tap adds the beans at half price", beans and beans[0]["offers"], json.dumps(beans)))

        s.empty_cart()
        s.add("cb-hzl-6")
        s.settle()
        s.open_drawer()
        s.drawer_plus("Hazelnut", times=4)  # 5 Hazelnut packs, tapped quickly
        s.settle(6000)
        lines = s.lines()
        hazelnut = sum(l["qty"] for l in lines if l["sku"] == "CB-HZL-6" and not l["gift"])
        copies = sum(l["qty"] for l in lines if l["gift"] == "hazelnut-b2g1")
        results.append(scenario("5 Hazelnut packs by quick taps (buy 2, get 1): exactly 1 free copy, so 6 packs and 2 free",
                                (hazelnut, copies) == (5, 1) and all(l["paid"] == 0 for l in lines if l["gift"]),
                                json.dumps(lines)))
        # Finding the offers: the Offers page in the menu shows all 25 with jump links; the home page a preview.
        page.goto(s.url("/collections/offers"), wait_until="domcontentloaded")
        cards = page.locator(".bxgy-card:visible").count()
        jumps = page.locator(".bxgy-home__nav a[href^='#bxgy-']").count()
        results.append(scenario("the Offers page shows all 25 offers with a jump link for each kind and the coupons",
                                cards == 25 and jumps == 4, f"{cards} cards, {jumps} jump links"))
        menu = page.locator("header a[href='/collections/offers']").count() > 0
        results.append(scenario("Offers is in the main menu", menu))
        page.goto(s.url("/"), wait_until="domcontentloaded")
        cards = page.locator(".bxgy-home .bxgy-card:visible").count()
        see_all = page.locator(".bxgy-home__nav-all[href='/collections/offers']").count() == 1
        results.append(scenario("the home page shows the first 6 of each kind and a See all link", cards == 16 and see_all,
                                f"{cards} cards"))
        results.append(scenario("no script errors on any page", not s.errors, "; ".join(s.errors[:3])))
        browser.close()
    print(f"{sum(results)} of {len(results)} passed")
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results" / "drawer_check.json").write_text(json.dumps(
        {"passed": sum(results), "total": len(results), "theme": theme, "date": time.strftime("%Y-%m-%d")}, indent=2),
        encoding="utf-8")
    return all(results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--theme", default="191324062006", help="theme id to preview")
    sys.exit(0 if run(parser.parse_args().theme) else 1)
