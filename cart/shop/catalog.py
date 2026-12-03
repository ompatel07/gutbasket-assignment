"""Reads products, packages, offers and coupons, fast enough for a catalog of lakhs of SKUs.

- Lookups go by primary key, in one query for the whole cart (WHERE sku IN (...)), never one per line.
- Product and package details are cached for a short time (CACHE_SECONDS), bounded in size (LRU).
  Prices change rarely; stock and coupon counts change constantly, so checkout always reads fresh.
- Search uses the FTS5 index; listing uses keyset pagination (WHERE sku > last), which stays fast on
  page 1,000 where OFFSET would scan everything before it. The shop's own range (featured) comes first.
"""
import re
import time
from collections import OrderedDict

from shop.packages import as_offer, Package
from shop.pricing import Coupon, Item, Offer

CACHE_SECONDS = 30
CACHE_SIZE = 50_000
PAGE_SIZE, MAX_PAGE = 20, 100
SKU_LIKE = re.compile(r"^[A-Za-z0-9-]+$")


class TtlCache:
    """A bounded dictionary whose entries expire: least recently used ones go first when it is full."""

    def __init__(self, seconds=CACHE_SECONDS, size=CACHE_SIZE):
        self.seconds, self.size, self.data = seconds, size, OrderedDict()

    def get(self, key, now):
        hit = self.data.get(key)
        if hit and hit[0] > now:
            self.data.move_to_end(key)
            return hit[1]
        return None

    def put(self, key, value, now):
        self.data[key] = (now + self.seconds, value)
        self.data.move_to_end(key)
        while len(self.data) > self.size:
            self.data.popitem(last=False)

    def drop(self, key):
        self.data.pop(key, None)


def product_from_row(r):
    return Item(r["sku"], r["name"], "product", r["category"], r["price_paise"], r["mrp_paise"], r["stock"],
                description=r["description"], featured=bool(r["featured"]))


def offer_from_row(r, skus):
    return Offer(r["id"], r["label"], r["kind"], skus, r["category"], r["buy"], r["get"], r["size"], r["price_paise"],
                 r["basis_points"], starts_at=r["starts_at"], ends_at=r["ends_at"])


class Catalog:
    def __init__(self, db):
        self.db = db
        self._items = TtlCache()     # sku -> Item
        self._packs = TtlCache()     # sku -> SKUs of the active packages that contain it
        self._offers = (0, ())       # (expires_at, offers)
        self._categories = (0, ())

    # --- items ------------------------------------------------------------------------------------
    def items(self, skus, fresh=False):
        """{sku: Item} for the SKUs that exist and are active. fresh=True skips the cache (checkout)."""
        now, found, missing = time.monotonic(), {}, []
        for sku in dict.fromkeys(skus):
            item = None if fresh else self._items.get(sku, now)
            if item:
                found[sku] = item
            else:
                missing.append(sku)
        for item in self._load(missing):
            found[item.sku] = item
            self._items.put(item.sku, item, now)
        return found

    def _load(self, skus):
        if not skus:
            return []
        conn, marks = self.db.conn(), ",".join("?" * len(skus))
        products = [product_from_row(r) for r in conn.execute(f"SELECT * FROM products WHERE active = 1 AND sku IN ({marks})", skus)]
        rest = list(set(skus) - {p.sku for p in products})  # only these can be packages
        if not rest:
            return products
        rows = conn.execute(f"SELECT * FROM bundles WHERE active = 1 AND sku IN ({','.join('?' * len(rest))})", rest).fetchall()
        if not rows:
            return products
        bundle_skus = [r["sku"] for r in rows]
        parts = {}
        for p in conn.execute(f"SELECT b.bundle_sku, b.sku, b.qty, p.price_paise, p.stock, p.active FROM bundle_items b "
                              f"JOIN products p ON p.sku = b.sku WHERE b.bundle_sku IN ({','.join('?' * len(bundle_skus))}) "
                              f"ORDER BY b.bundle_sku, b.sku", bundle_skus):
            parts.setdefault(p["bundle_sku"], []).append(p)
        bundles = []
        for r in rows:
            comps = parts.get(r["sku"], [])
            if not comps or not all(c["active"] for c in comps):
                continue  # a package with a missing or retired component cannot be sold
            mrp = sum(c["price_paise"] * c["qty"] for c in comps)
            stock = min(c["stock"] // c["qty"] for c in comps)
            bundles.append(Item(r["sku"], r["name"], "bundle", "bundle", r["price_paise"], max(mrp, r["price_paise"]),
                                stock, tuple((c["sku"], c["qty"]) for c in comps), r["description"], rule=r["rule"]))
        return products + bundles

    def forget(self, skus):
        """After a price or stock change by an admin tool."""
        for sku in skus:
            self._items.drop(sku)
            self._packs.drop(sku)

    # --- packages ---------------------------------------------------------------------------------
    def packages_with(self, skus):
        """{sku: (package SKUs that contain it)} for these SKUs, cached like items."""
        now, found, missing = time.monotonic(), {}, []
        for sku in dict.fromkeys(skus):
            hit = self._packs.get(sku, now)
            if hit is None:
                missing.append(sku)
            else:
                found[sku] = hit
        if missing:
            got = {sku: [] for sku in missing}
            for r in self.db.conn().execute(
                    f"SELECT i.sku, i.bundle_sku FROM bundle_items i JOIN bundles b ON b.sku = i.bundle_sku "
                    f"WHERE b.active = 1 AND i.sku IN ({','.join('?' * len(missing))}) ORDER BY i.bundle_sku", missing):
                got[r["sku"]].append(r["bundle_sku"])
            for sku, packs in got.items():
                found[sku] = tuple(packs)
                self._packs.put(sku, tuple(packs), now)
        return found

    def package_offers(self, skus, fresh=False):
        """(offers, suggestions) for a cart. Every package whose items are all in the cart becomes an
        automatic offer (auto-bundling: the package price for items bought separately). Packages that
        need one or two more items become suggestions."""
        have = set(skus)
        candidates = sorted({p for packs in self.packages_with(skus).values() for p in packs})
        offers, suggestions = [], []
        for item in self.items(candidates, fresh).values():
            missing = [(s, q) for s, q in item.components if s not in have]
            package = Package(item.sku, item.name, item.price, item.components, item.rule, None)
            if not missing:
                offers.append(as_offer(package))
            elif len(missing) <= 2 and len(missing) < len(item.components):
                suggestions.append((item, missing))
        return offers, suggestions

    def packages_containing(self, sku):
        packs = self.packages_with([sku]).get(sku, ())
        found = self.items(list(packs))
        return [found[p] for p in packs if p in found]

    # --- offers and coupons -----------------------------------------------------------------------
    def offers(self):
        """Every active offer with its dates; pricing decides which are running at that moment."""
        expires, offers = self._offers
        if expires > time.monotonic():
            return offers
        conn, found = self.db.conn(), []
        for o in conn.execute("SELECT * FROM offers WHERE active = 1 ORDER BY id"):
            skus = frozenset(r[0] for r in conn.execute("SELECT sku FROM offer_items WHERE offer_id = ?", (o["id"],)))
            found.append(offer_from_row(o, skus))
        self._offers = (time.monotonic() + CACHE_SECONDS, tuple(found))
        return self._offers[1]

    def coupon(self, code):
        """Always fresh: used_count changes with every order."""
        row = self.db.conn().execute("SELECT * FROM coupons WHERE code = ?", (code,)).fetchone()
        if not row:
            return None
        return Coupon(row["code"], row["kind"], row["value"], row["max_discount"], row["order_above"], row["applies_kind"],
                      row["applies_value"], bool(row["combinable"]), row["starts_at"], row["ends_at"], row["max_uses"],
                      row["used_count"], row["per_customer"], bool(row["active"]))

    def customer_uses(self, code, customer_id):
        return self.db.conn().execute("SELECT COUNT(*) FROM coupon_redemptions WHERE code = ? AND customer_id = ?",
                                      (code, customer_id)).fetchone()[0]

    # --- browsing ---------------------------------------------------------------------------------
    def categories(self):
        """[(category, products)] for the shop's menu, cached."""
        expires, found = self._categories
        if expires > time.monotonic():
            return found
        rows = self.db.conn().execute("SELECT category, COUNT(*) FROM products WHERE active = 1 GROUP BY category").fetchall()
        self._categories = (time.monotonic() + CACHE_SECONDS, tuple((r[0], r[1]) for r in rows))
        return self._categories[1]

    def featured(self, category=None, text=""):
        """The shop's own range (a few dozen items, read through their own index), optionally in one
        category or matching every word of `text` the way the search index does (as word prefixes).
        Asking the search index instead would mean reading every match in the whole catalog to find
        these few: a lakh of names contain "cold"."""
        if text and not words_of(text):
            return []
        sql, args = "SELECT sku FROM products WHERE featured = 1 AND active = 1", []
        if category:
            sql, args = sql + " AND category = ?", [category]
        # In the small index's own order (category, sku), then sorted here: asking SQLite for SKU order
        # made it walk the whole SKU index of 5 lakh rows to avoid sorting these few.
        skus = sorted(r[0] for r in self.db.conn().execute(sql + " ORDER BY category, sku", args))
        found = self.items(skus)
        return [found[sku] for sku in skus if sku in found and (not text or has_words(found[sku], text))]

    def search(self, text="", after="", limit=PAGE_SIZE, category=None):
        """Products of the wider catalog (not featured) matching `text` (SKU prefix or words in the name)
        or in `category`, one page at a time: pass the last SKU of a page as `after`. Listings and SKU
        prefixes come in SKU order; word searches in the order the products were added."""
        limit = max(1, min(int(limit), MAX_PAGE))
        text = (text or "").strip()
        conn = self.db.conn()
        if category:
            skus = [r[0] for r in conn.execute("SELECT sku FROM products WHERE category = ? AND sku > ? AND active = 1 "
                                               "AND featured = 0 ORDER BY sku LIMIT ?", (category, after, limit))]
        elif not text:
            skus = [r[0] for r in conn.execute("SELECT sku FROM products WHERE active = 1 AND featured = 0 AND sku > ? "
                                               "ORDER BY sku LIMIT ?", (after, limit))]
        elif SKU_LIKE.match(text) and any(ch.isdigit() for ch in text):
            prefix = text.upper()  # SKU prefix: a range on the primary key index
            skus = [r[0] for r in conn.execute(
                "SELECT sku FROM products WHERE active = 1 AND featured = 0 AND sku >= ? AND sku < ? AND sku > ? "
                "ORDER BY sku LIMIT ?", (prefix, prefix + "￿", after, limit))]
        else:
            skus = self.by_words(text, after, limit)
        found = self.items(skus)
        return [found[sku] for sku in skus if sku in found]

    def by_words(self, text, after="", limit=MAX_PAGE):
        """SKUs of the wider catalog whose name or SKU has every word of `text`, in the order they were
        added (rowid), one page at a time. The FTS5 index hands its matches over in rowid order, so a
        page reads only about `limit` of them even when a lakh of names match. Sorting by SKU instead
        made SQLite read and sort every match first: 100 ms and more on 5 lakh SKUs (peak.py).
        Without FTS5, LIKE walks the table in the same order (words anywhere, not just prefixes)."""
        words = words_of(text)
        if not words:
            return []
        conn, start = self.db.conn(), 0
        if after:
            row = conn.execute("SELECT rowid FROM products WHERE sku = ?", (after,)).fetchone()
            if not row:
                return []  # an unknown cursor: no further pages rather than page 1 again
            start = row[0]
        if self.db.fts:
            sql = ("SELECT p.sku FROM product_search s JOIN products p ON p.rowid = s.rowid WHERE product_search MATCH ? "
                   "AND s.rowid > ? AND p.active = 1 AND p.featured = 0 ORDER BY s.rowid LIMIT ?")
            args = [fts_words(text), start, limit]
        else:
            sql = ("SELECT sku FROM products WHERE rowid > ? AND " + " AND ".join("(name LIKE ? OR sku LIKE ?)" for _ in words)
                   + " AND active = 1 AND featured = 0 ORDER BY rowid LIMIT ?")
            args = [start] + [pattern for w in words for pattern in (f"%{w}%", f"%{w}%")] + [limit]
        return [r[0] for r in conn.execute(sql, args)]

    def bundles(self, limit=PAGE_SIZE, text=""):
        """Packages: made by hand first, then rule-made, then the generated value packs."""
        limit = max(1, min(int(limit), MAX_PAGE))
        sql, args = "SELECT sku FROM bundles WHERE active = 1", []
        for word in re.findall(r"[A-Za-z0-9]+", text or "")[:6]:
            sql += " AND (name LIKE ? OR sku LIKE ?)"
            args += [f"%{word}%", f"%{word}%"]
        sql += " ORDER BY CASE WHEN rule IS NULL THEN 0 WHEN rule = 'VALUE' THEN 2 ELSE 1 END, sku LIMIT ?"
        skus = [r[0] for r in self.db.conn().execute(sql, args + [limit])]
        found = self.items(skus)
        return [found[sku] for sku in skus if sku in found]


def words_of(text):
    """The words of a search, as the search index splits them: letters and digits, at most six."""
    return re.findall(r"[A-Za-z0-9]+", text or "")[:6]


def fts_words(text):
    """A safe FTS5 query: each word as a quoted prefix, at most six."""
    return " ".join(f'"{w}"*' for w in words_of(text))


def has_words(item, text):
    """True if every word of `text` starts a word of the item's SKU or name, case ignored: the same rule
    as the FTS5 query above, for the few items of the shop's own range."""
    tokens = re.findall(r"[a-z0-9]+", f"{item.sku} {item.name}".lower())
    return all(any(t.startswith(w.lower()) for t in tokens) for w in words_of(text))
