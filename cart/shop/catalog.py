"""Reads products, packages, offers and coupons, fast enough for a catalog of lakhs of SKUs.

- Lookups go by primary key, in one query for the whole cart (WHERE sku IN (...)), never one per line.
- Product and package details are cached for a short time (CACHE_SECONDS), bounded in size (LRU).
  Prices change rarely; stock and coupon counts change constantly, so checkout always reads fresh.
- Search uses the FTS5 index; listing uses keyset pagination (WHERE sku > last), which stays fast on
  page 1,000 where OFFSET would scan everything before it.
"""
import re
import time
from collections import OrderedDict

from shop.pricing import Coupon, Item, Offer

CACHE_SECONDS = 30
CACHE_SIZE = 50_000
PAGE_SIZE, MAX_PAGE = 20, 100
SKU_LIKE = re.compile(r"^[A-Za-z0-9-]+$")


class Catalog:
    def __init__(self, db):
        self.db = db
        self._items = OrderedDict()   # sku -> (expires_at, Item)
        self._offers = (0, ())        # (expires_at, offers)

    # --- items ------------------------------------------------------------------------------------
    def items(self, skus, fresh=False):
        """{sku: Item} for the SKUs that exist and are active. fresh=True skips the cache (checkout)."""
        now, found, missing = time.monotonic(), {}, []
        for sku in dict.fromkeys(skus):
            cached = None if fresh else self._items.get(sku)
            if cached and cached[0] > now:
                self._items.move_to_end(sku)
                found[sku] = cached[1]
            else:
                missing.append(sku)
        for item in self._load(missing):
            found[item.sku] = item
            self._remember(item, now)
        return found

    def _load(self, skus):
        if not skus:
            return []
        conn, marks = self.db.conn(), ",".join("?" * len(skus))
        products = [Item(r["sku"], r["name"], "product", r["category"], r["price_paise"], r["mrp_paise"], r["stock"])
                    for r in conn.execute(f"SELECT * FROM products WHERE active = 1 AND sku IN ({marks})", skus)]
        rows = conn.execute(f"SELECT * FROM bundles WHERE active = 1 AND sku IN ({marks})", skus).fetchall()
        if not rows:
            return products
        bundle_skus = [r["sku"] for r in rows]
        parts = {}
        for p in conn.execute(f"SELECT b.bundle_sku, b.sku, b.qty, p.price_paise, p.stock, p.active FROM bundle_items b "
                              f"JOIN products p ON p.sku = b.sku WHERE b.bundle_sku IN ({','.join('?' * len(bundle_skus))})",
                              bundle_skus):
            parts.setdefault(p["bundle_sku"], []).append(p)
        bundles = []
        for r in rows:
            comps = parts.get(r["sku"], [])
            if not comps or not all(c["active"] for c in comps):
                continue  # a package with a missing or retired component cannot be sold
            mrp = sum(c["price_paise"] * c["qty"] for c in comps)
            stock = min(c["stock"] // c["qty"] for c in comps)
            bundles.append(Item(r["sku"], r["name"], "bundle", "bundle", r["price_paise"], max(mrp, r["price_paise"]),
                                stock, tuple((c["sku"], c["qty"]) for c in comps)))
        return products + bundles

    def _remember(self, item, now):
        self._items[item.sku] = (now + CACHE_SECONDS, item)
        self._items.move_to_end(item.sku)
        while len(self._items) > CACHE_SIZE:
            self._items.popitem(last=False)

    def forget(self, skus):
        """After a price or stock change by an admin tool."""
        for sku in skus:
            self._items.pop(sku, None)

    # --- offers and coupons -----------------------------------------------------------------------
    def offers(self):
        expires, offers = self._offers
        if expires > time.monotonic():
            return offers
        conn, found = self.db.conn(), []
        for o in conn.execute("SELECT * FROM offers WHERE active = 1"):
            skus = frozenset(r[0] for r in conn.execute("SELECT sku FROM offer_items WHERE offer_id = ?", (o["id"],)))
            found.append(Offer(o["id"], o["label"], o["buy"], o["get"], skus))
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
    def search(self, text="", after="", limit=PAGE_SIZE):
        """Products and packages matching `text` (SKU prefix or words in the name), in SKU order, one page
        at a time: pass the last SKU of a page as `after` to get the next one."""
        limit = max(1, min(int(limit), MAX_PAGE))
        text = (text or "").strip()
        conn = self.db.conn()
        if not text:
            skus = [r[0] for r in conn.execute("SELECT sku FROM products WHERE active = 1 AND sku > ? ORDER BY sku LIMIT ?",
                                               (after, limit))]
        elif SKU_LIKE.match(text) and any(ch.isdigit() for ch in text):
            prefix = text.upper()  # SKU prefix: a range on the primary key index
            skus = [r[0] for r in conn.execute(
                "SELECT sku FROM products WHERE active = 1 AND sku >= ? AND sku < ? AND sku > ? ORDER BY sku LIMIT ?",
                (prefix, prefix + "￿", after, limit))]
        else:
            words = " ".join(f'"{w}"*' for w in re.findall(r"[A-Za-z0-9]+", text)[:6])
            if not words:
                return []
            skus = [r[0] for r in conn.execute(
                "SELECT p.sku FROM product_search s JOIN products p ON p.rowid = s.rowid "
                "WHERE product_search MATCH ? AND p.active = 1 AND p.sku > ? ORDER BY p.sku LIMIT ?", (words, after, limit))]
        found = self.items(skus)
        return [found[sku] for sku in skus if sku in found]

    def bundles(self, limit=PAGE_SIZE):
        # Named packages (PK-STARTER) before numbered ones (PK-00001).
        skus = [r[0] for r in self.db.conn().execute(
            "SELECT sku FROM bundles WHERE active = 1 ORDER BY sku GLOB 'PK-[0-9]*', sku LIMIT ?",
            (max(1, min(int(limit), MAX_PAGE)),))]
        found = self.items(skus)
        return [found[sku] for sku in skus if sku in found]
