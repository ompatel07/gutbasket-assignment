"""Draws the product pictures in shopify/images/: the shop's category drawing (cart/public/img) with the
product's name, on a soft colour picked from the SKU. Run once; existing pictures are kept.

    python shopify/pictures.py

The 10,000 big-range products share one picture per product type (range-<type>.png), uploaded once.
Uses Playwright with Chrome to draw, a development tool only.
"""
import hashlib
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from catalog import BIG_TYPES, handle, products  # noqa: E402

OUT = HERE / "images"
DRAWINGS = HERE.parent / "cart" / "public" / "img"
TONES = ["#f1e6da", "#e6efe9", "#efe7f3", "#f6efd9", "#e4edf3", "#f3e3e0"]
DRAWING = {"cold-brew": "cold-brew", "beans": "beans", "instant": "instant", "brewers": "brewers",
           "accessories": "accessories", "gifts": "bundle"}
GIFT_DRAWING = {"GF-DRP-05": "beans", "GF-CBT-02": "cold-brew", "GF-SCP-01": "accessories", "GF-CLP-02": "accessories"}
BIG_DRAWING = {"LOT": "beans", "BAT": "cold-brew", "JAR": "instant", "DRP": "beans"}


def range_picture(prefix):
    return OUT / f"range-{prefix.lower()}.png"


def jobs():
    """(path, drawing, label, line under the label, colour key) for every picture still to draw."""
    out = [(OUT / f"{handle(p['sku'])}.png", GIFT_DRAWING.get(p["sku"], DRAWING[p["category"]]),
            p["title"].split(" (")[0], "DAILY BREW", p["sku"]) for p in products()]
    out += [(range_picture(prefix), BIG_DRAWING[prefix], name, "DAILY BREW · BIG RANGE", prefix)
            for prefix, name in BIG_TYPES.items()]
    return [job for job in out if not job[0].exists()]


HERO = OUT / "daily-brew-hero.png"


def hero(page):
    """The home page banner: the shop's drawings on a dark coffee background (the headline is drawn by the theme)."""
    art = "".join(
        f'<div style="width:300px;height:300px;transform:rotate({turn}deg)">'
        + (DRAWINGS / f"{name}.svg").read_text(encoding="utf-8").replace("<svg ", '<svg width="300" height="300" ') + "</div>"
        for name, turn in (("cold-brew", -6), ("beans", 4), ("brewers", -3), ("bundle", 6)))
    page.set_viewport_size({"width": 2400, "height": 1000})
    page.set_content(f"""<html><body style="margin:0;width:2400px;height:1000px;overflow:hidden;
        background:radial-gradient(circle at 75% 40%,#7a4a2c 0,#3b2418 55%,#24150e 100%);display:flex;
        align-items:center;justify-content:flex-end;gap:36px;padding-right:120px;box-sizing:border-box">{art}</body></html>""")
    page.screenshot(path=str(HERO))
    page.set_viewport_size({"width": 800, "height": 800})
    print("drew", HERO.name)


def main():
    todo = jobs()
    if HERO.exists() and not todo:
        return print("every picture is there")
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": 800, "height": 800})
        for path, drawing, label, under, key in todo:
            svg = (DRAWINGS / f"{drawing}.svg").read_text(encoding="utf-8")
            tone = TONES[int(hashlib.md5(key.encode()).hexdigest(), 16) % len(TONES)]
            page.set_content(f"""<html><body style="margin:0;width:800px;height:800px;background:{tone};display:flex;
                flex-direction:column;align-items:center;justify-content:center;font-family:Segoe UI,Arial,sans-serif">
                <div style="width:440px;height:440px">{svg.replace('<svg ', '<svg width="440" height="440" ')}</div>
                <div style="margin-top:28px;font-size:40px;font-weight:700;color:#2b1d14;text-align:center;max-width:700px">{label}</div>
                <div style="margin-top:8px;font-size:26px;color:#5f5a52;letter-spacing:2px">{under}</div></body></html>""")
            page.screenshot(path=str(path))
            print("drew", path.name)
        if not HERO.exists():
            hero(page)
        browser.close()


if __name__ == "__main__":
    main()
