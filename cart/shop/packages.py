"""Packages made by rules, priced exactly, and checked.

A rule says which items go together and how much cheaper the package is than buying them
separately. The generator applies every rule to the shop's own range (featured products), so a new
cold brew flavour gets its Party Pack without anyone typing it in. One price formula for all:

    price = items' total − the rule's discount, rounded DOWN to a whole price ending in 9 rupees,
            and kept below what the same items cost with today's or announced offers

so a package is never dearer than its own items, now or during an offer already on the calendar.
The SKU comes from the items (PK-<rule>-<hash>), so running the generator again gives the same SKUs:
prices follow price changes, and a package whose item was retired is switched off.

    python -m shop.packages data/cart.db           # regenerate and reprice, then check
"""
import hashlib
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timezone

from shop.deals import plan
from shop.money import percent_of


@dataclass(frozen=True)
class Rule:
    code: str
    name: str                       # "{item}" becomes the anchor item's short name
    off_bp: int                     # discount on the items' total, in basis points (1000 = 10%)
    each_of: str | None = None      # one package per featured product of this category...
    each_qty: int = 1               # ...with this many of it
    one_of_every: str | None = None  # one package holding one of every featured product of this category
    plus: tuple = ()                # items added to every package of the rule: ((sku, qty), ...)
    blurb: str = ""


RULES = (
    Rule("PARTY", "Party Pack: 2 × {item}", 1000, each_of="cold-brew", each_qty=2,
         blurb="Two 6-packs of the same flavour for a party or a busy week."),
    Rule("KIT", "{item} Brew Kit", 1200, each_of="brewers", plus=(("BN-MED-250", 1),),
         blurb="The brewer and a 250 g bag of Medium Roast beans to start with."),
    Rule("TRIO", "Origins Trio", 1500, plus=(("BN-MED-250", 1), ("BN-COO-250", 1), ("BN-ARK-250", 1)),
         blurb="Three Indian origins side by side: Chikmagalur, Coorg and Araku, 250 g each."),
    Rule("TASTING", "Cold Brew Tasting Box", 2000, one_of_every="cold-brew",
         blurb="One 6-pack of every cold brew flavour we make."),
    Rule("DESK", "Desk Coffee Set", 1000, plus=(("IN-100", 1), ("AC-MUG-350", 1)),
         blurb="An instant coffee jar and a mug for the office."),
)


@dataclass(frozen=True)
class Package:
    sku: str
    name: str
    price: int
    parts: tuple          # ((sku, qty), ...) sorted by SKU
    rule: str | None      # None: made by hand
    off_bp: int | None
    description: str = ""


# --- the price formula ------------------------------------------------------------------------------
def ends_in_9(paise):
    """The largest whole-rupee price ending in 9 that is not above `paise`: 1,406.24 → 1,399."""
    return ((paise // 100 + 1) // 10 * 10 - 1) * 100


def package_price(full, off_bp, with_offers=None):
    """full: the items' total in paise. with_offers: what the items cost with the best offers, if less."""
    price = ends_in_9(full - percent_of(full, off_bp))
    if with_offers is not None:
        price = min(price, ends_in_9(with_offers - 1))  # strictly cheaper than the items with offers
    return price


def with_offers(parts, products, offers):
    """What these items cost as separate cart lines with the best mix of `offers` (shop/deals.py)."""
    units = {sku: (qty, products[sku].price, products[sku].category) for sku, qty in parts}
    uses, _ = plan(units, offers)
    return sum(products[sku].price * qty for sku, qty in parts) - sum(use.saving for use in uses)


# --- generating ---------------------------------------------------------------------------------------
def short(name):
    """'Hazelnut Cold Brew (6 × 200 ml)' → 'Hazelnut Cold Brew'."""
    return re.sub(r"\s*\(.*\)\s*$", "", name)


def merged(parts):
    total = {}
    for sku, qty in parts:
        total[sku] = total.get(sku, 0) + qty
    return tuple(sorted(total.items()))


def sku_for(rule_code, parts):
    digest = hashlib.sha1("|".join(f"{s}:{q}" for s, q in parts).encode("utf-8")).hexdigest()[:6].upper()
    return f"PK-{rule_code}-{digest}"


def rule_parts(rule, products):
    """(parts, anchor product or None) for every package this rule makes from these products."""
    if any(sku not in products for sku, _ in rule.plus):
        return  # a fixed item is missing or retired: the rule makes nothing
    own_range = sorted((p for p in products.values() if p.featured), key=lambda p: p.sku)
    if rule.each_of:
        for p in own_range:
            if p.category == rule.each_of and p.sku not in dict(rule.plus):
                yield merged(((p.sku, rule.each_qty),) + rule.plus), p
    elif rule.one_of_every:
        yield merged(tuple((p.sku, 1) for p in own_range if p.category == rule.one_of_every) + rule.plus), None
    else:
        yield merged(rule.plus), None


def describe(rule, parts, products):
    items = ", ".join(f"{qty} × {short(products[sku].name)}" for sku, qty in parts)
    return f"{rule.blurb} Contains {items}. At least {rule.off_bp / 100:g}% less than buying them separately."


def as_offer(package):
    from shop.pricing import Offer  # here, not at the top: pricing does not need this module
    return Offer(package.sku, f"Package price: {package.name}", "package", skus=frozenset(s for s, _ in package.parts),
                 price=package.price, parts=package.parts)


def generate(products, offers, hand_made, rules=RULES):
    """products: {sku: Item}, active ones only. offers: automatic offers that have not ended.
    hand_made: [Package]. Returns one Package per new combination of items, in a fixed order."""
    seen = {p.parts for p in hand_made}
    competing = list(offers) + [as_offer(p) for p in hand_made]
    made = []
    for rule in rules:
        for parts, anchor in rule_parts(rule, products):
            if parts in seen or sum(q for _, q in parts) < 2:
                continue  # the same items as an existing package, or not really a package
            seen.add(parts)
            full = sum(products[sku].price * qty for sku, qty in parts)
            price = package_price(full, rule.off_bp, with_offers(parts, products, competing))
            name = rule.name.format(item=short(anchor.name)) if anchor else rule.name
            made.append(Package(sku_for(rule.code, parts), name, price, parts, rule.code, rule.off_bp,
                                describe(rule, parts, products)))
    return made


# --- the database side ----------------------------------------------------------------------------------
def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load(db, now):
    """(active products, offers not yet ended, packages) from the database."""
    from shop.catalog import offer_from_row, product_from_row
    conn = db.conn()
    products = {r["sku"]: product_from_row(r) for r in conn.execute("SELECT * FROM products WHERE active = 1")}
    offers = []
    for row in conn.execute("SELECT * FROM offers WHERE active = 1 AND (ends_at IS NULL OR ends_at >= ?)", (now,)):
        skus = frozenset(r[0] for r in conn.execute("SELECT sku FROM offer_items WHERE offer_id = ?", (row["id"],)))
        offers.append(offer_from_row(row, skus))
    parts = {}
    for r in conn.execute("SELECT bundle_sku, sku, qty FROM bundle_items ORDER BY bundle_sku, sku"):
        parts.setdefault(r["bundle_sku"], []).append((r["sku"], r["qty"]))
    packages = [Package(r["sku"], r["name"], r["price_paise"], tuple(parts.get(r["sku"], ())), r["rule"], r["off_bp"],
                        r["description"]) for r in conn.execute("SELECT * FROM bundles WHERE active = 1 ORDER BY sku")]
    return products, offers, packages


def refresh(db, now=None, rules=RULES):
    """Regenerates rule packages and reprices every generated package from today's prices and offers.
    Returns {"made", "updated", "retired"}."""
    now = now or utc_now()
    products, offers, packages = load(db, now)
    hand_made = [p for p in packages if p.rule is None]
    fresh = {p.sku: p for p in generate(products, offers, hand_made, rules)}
    codes = {r.code for r in rules}
    competing = list(offers) + [as_offer(p) for p in hand_made]
    counts = {"made": 0, "updated": 0, "retired": 0}
    with db.transaction() as conn:
        for p in packages:
            if p.rule is None or p.sku in fresh:
                continue
            if p.rule in codes or any(sku not in products for sku, _ in p.parts):
                conn.execute("UPDATE bundles SET active = 0 WHERE sku = ?", (p.sku,))  # the rule no longer makes it
                counts["retired"] += 1
                continue
            full = sum(products[sku].price * qty for sku, qty in p.parts)  # a stored generated package (VALUE)
            price = package_price(full, p.off_bp, with_offers(p.parts, products, competing))
            if price != p.price:
                conn.execute("UPDATE bundles SET price_paise = ? WHERE sku = ?", (price, p.sku))
                counts["updated"] += 1
        known = {r[0] for r in conn.execute("SELECT sku FROM bundles")}
        for p in fresh.values():
            counts["updated" if p.sku in known else "made"] += 1
            conn.execute("INSERT INTO bundles (sku, name, price_paise, active, description, rule, off_bp) "
                         "VALUES (?, ?, ?, 1, ?, ?, ?) ON CONFLICT (sku) DO UPDATE SET name = excluded.name, "
                         "price_paise = excluded.price_paise, active = 1, description = excluded.description",
                         (p.sku, p.name, p.price, p.description, p.rule, p.off_bp))
            conn.execute("DELETE FROM bundle_items WHERE bundle_sku = ?", (p.sku,))
            conn.executemany("INSERT INTO bundle_items VALUES (?, ?, ?)", [(p.sku, sku, qty) for sku, qty in p.parts])
    return counts


# --- the checks ---------------------------------------------------------------------------------------
def check(db, now=None):
    """Recomputes every active package. Returns {"checked": n, "problems": [text, ...]}: empty is good."""
    now = now or utc_now()
    products, offers, packages = load(db, now)
    competing = list(offers) + [as_offer(p) for p in packages if p.rule is None]
    problems, seen = [], {}
    for p in packages:
        if any(sku not in products for sku, _ in p.parts) or not p.parts:
            problems.append(f"{p.sku}: an item is missing or retired")
            continue
        if sum(q for _, q in p.parts) < 2:
            problems.append(f"{p.sku}: fewer than 2 items")
        if p.parts in seen:
            problems.append(f"{p.sku}: the same items as {seen[p.parts]}")
        seen[p.parts] = p.sku
        full = sum(products[sku].price * qty for sku, qty in p.parts)
        cheapest = with_offers(p.parts, products, [o for o in competing if o.id != p.sku])
        if p.price >= full:
            problems.append(f"{p.sku}: costs {p.price} paise, not less than its items ({full})")
        if p.price >= cheapest:
            problems.append(f"{p.sku}: costs {p.price} paise, not less than its items with offers ({cheapest})")
        if p.rule is None:
            continue
        if p.price != package_price(full, p.off_bp, cheapest):
            problems.append(f"{p.sku}: price {p.price} differs from the formula ({package_price(full, p.off_bp, cheapest)})")
        if full - p.price < percent_of(full, p.off_bp):
            problems.append(f"{p.sku}: saves less than its rule's {p.off_bp / 100:g}%")
        if p.price % 100 or p.price // 100 % 10 != 9:
            problems.append(f"{p.sku}: price does not end in 9 rupees")
    return {"checked": len(packages), "problems": problems}


if __name__ == "__main__":
    from shop.db import Database
    database = Database(sys.argv[1])
    print(refresh(database))
    print(check(database))
