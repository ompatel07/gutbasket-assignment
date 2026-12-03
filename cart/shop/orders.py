"""Places orders safely when many customers check out at the same moment.

The rules that keep it correct under load:
1. The price is computed again on the server; the client's total is only compared ("price_changed").
2. Everything that must not be oversold happens in ONE transaction, and every step is a conditional
   write that checks and changes in the same statement:
      UPDATE products SET stock = stock - 2 WHERE sku = ? AND stock >= 2
   If two customers want the last unit, exactly one update matches; the other gets "out_of_stock".
   The coupon works the same way (used_count < max_uses), so a "first 100 customers" code is never
   used 101 times.
3. SKUs are updated in sorted order, so on a database with row locks two orders can never lock the
   same rows in opposite orders (no deadlocks).
4. Every checkout carries an idempotency key. A retried or double-clicked checkout returns the order
   it already created instead of creating a second one.
"""
import hashlib
import json
import re
import sqlite3
import uuid
from datetime import datetime, timezone

from shop.pricing import CartError, normalise, quote, units_needed

CUSTOMER = re.compile(r"^[A-Za-z0-9@._+-]{3,64}$")
KEY = re.compile(r"^[A-Za-z0-9_-]{8,100}$")
COUPON = re.compile(r"^[A-Za-z0-9]{3,30}$")


def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Orders:
    def __init__(self, db, catalog, clock=utc_now):
        self.db, self.catalog, self.clock = db, catalog, clock

    # --- the live cart ------------------------------------------------------------------------
    def price(self, raw_lines, coupon_code=None, customer_id=None, payment="prepaid"):
        """(quote, suggestions) for the cart page. No side effects; cached product details are fine here.
        Suggestions are packages the cart is one or two items away from."""
        cart = normalise(raw_lines)
        q, _, near = self._quote(cart, clean_coupon(coupon_code), clean_customer(customer_id), payment, fresh=False)
        return q, self.suggest(near)

    def _quote(self, cart, code, customer_id, payment, fresh):
        skus = [sku for sku, _ in cart]
        items = self.catalog.items(skus, fresh=fresh)
        packages, near = self.catalog.package_offers(skus, fresh=fresh)
        coupon = self.catalog.coupon(code) if code and COUPON.match(code) else None
        uses = self.catalog.customer_uses(code, customer_id) if coupon and customer_id else 0
        q = quote(items, cart, list(self.catalog.offers()) + packages, coupon, uses, self.clock(), payment, code)
        return q, items, near

    def suggest(self, near, limit=3):
        missing = self.catalog.items([sku for _, parts in near for sku, _ in parts])
        out = []
        for package, parts in near:
            if all(sku in missing for sku, _ in parts):
                out.append({"sku": package.sku, "name": package.name, "price_paise": package.price,
                            "saving_paise": package.mrp - package.price,
                            "missing": [{"sku": sku, "name": missing[sku].name, "qty": qty, "price_paise": missing[sku].price,
                                         "category": missing[sku].category}
                                        for sku, qty in parts]})
        out.sort(key=lambda s: (len(s["missing"]), -s["saving_paise"], s["sku"]))
        return out[:limit]

    # --- checkout -------------------------------------------------------------------------------
    def place(self, customer_id, raw_lines, coupon_code=None, payment="prepaid", idempotency_key="",
              expected_total=None):
        """Returns (order, replayed). Raises CartError with a code the cart page can act on."""
        customer_id = clean_customer(customer_id)
        if not customer_id or not CUSTOMER.match(customer_id):
            raise CartError("bad_customer", "Give a customer id of 3 to 64 letters, digits or @._+-.")
        if not isinstance(idempotency_key, str) or not KEY.match(idempotency_key):
            raise CartError("bad_idempotency_key", "Each checkout needs a unique key of 8 to 100 characters.")
        cart, code = normalise(raw_lines), clean_coupon(coupon_code)
        fingerprint = request_hash(customer_id, cart, code, payment)
        existing = self._by_key(self.db.conn(), idempotency_key, fingerprint)
        if existing:
            return existing, True

        q, items, _ = self._quote(cart, code, customer_id, payment, fresh=True)
        if q.problems:
            raise CartError(q.problems[0]["code"], q.problems[0]["message"], quote=q.as_dict())
        if expected_total is not None and expected_total != q.total:
            raise CartError("price_changed", "The price changed since the cart was shown. Please check the new total.",
                            quote=q.as_dict())
        try:
            with self.db.transaction() as conn:
                existing = self._by_key(conn, idempotency_key, fingerprint)  # a retry that raced the first try
                if existing:
                    return existing, True
                take_stock(conn, units_needed(q.lines, items))
                if q.coupon_code:  # None when the offers alone were cheaper: the coupon is not used up
                    redeem(conn, q.coupon_code, customer_id, self.catalog.coupon(q.coupon_code))
                order_id = new_order_id()
                save(conn, order_id, idempotency_key, fingerprint, customer_id, q, self.clock())
        except sqlite3.IntegrityError:  # the same key committed by another server in between (Postgres case)
            existing = self._by_key(self.db.conn(), idempotency_key, fingerprint)
            if existing:
                return existing, True
            raise
        return self.get(order_id), False

    def _by_key(self, conn, key, fingerprint):
        row = conn.execute("SELECT id, request_hash FROM orders WHERE idempotency_key = ?", (key,)).fetchone()
        if not row:
            return None
        if row["request_hash"] != fingerprint:
            raise CartError("idempotency_key_reused", "This checkout key was already used for a different cart.")
        return self.get(row["id"], conn)

    def get(self, order_id, conn=None):
        conn = conn or self.db.conn()
        order = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        if not order:
            return None
        lines = conn.execute("SELECT * FROM order_lines WHERE order_id = ? ORDER BY line_no", (order_id,)).fetchall()
        result = {k: order[k] for k in order.keys() if k not in ("request_hash", "idempotency_key")}
        result["lines"] = [{k: line[k] for k in line.keys() if k != "order_id"} for line in lines]
        return result


# --- the steps inside the transaction, each one small and explainable ------------------------------
def take_stock(conn, need):
    for sku, qty in sorted(need.items()):  # fixed order: no deadlocks on databases with row locks
        changed = conn.execute("UPDATE products SET stock = stock - ? WHERE sku = ? AND active = 1 AND stock >= ?",
                               (qty, sku, qty)).rowcount
        if changed != 1:
            row = conn.execute("SELECT stock FROM products WHERE sku = ?", (sku,)).fetchone()
            available = row["stock"] if row else 0
            raise CartError("out_of_stock", f"Only {available} of {sku} left.", sku=sku, available=available)


def redeem(conn, code, customer_id, coupon):
    changed = conn.execute("UPDATE coupons SET used_count = used_count + 1 WHERE code = ? AND active = 1 "
                           "AND (max_uses IS NULL OR used_count < max_uses)", (code,)).rowcount
    if changed != 1:
        raise CartError("coupon_used_up", f"{code} has just been fully used.")
    # The coupon row is now locked by this transaction, so this count cannot change under us.
    if coupon.per_customer is not None:
        used = conn.execute("SELECT COUNT(*) FROM coupon_redemptions WHERE code = ? AND customer_id = ?",
                            (code, customer_id)).fetchone()[0]
        if used >= coupon.per_customer:
            raise CartError("coupon_already_used", f"You have already used {code}.")


def save(conn, order_id, key, fingerprint, customer_id, q, now):
    conn.execute("INSERT INTO orders (id, idempotency_key, request_hash, customer_id, subtotal_paise, offer_paise, "
                 "coupon_paise, shipping_paise, cod_fee_paise, total_paise, coupon_code, payment, created_at) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                 (order_id, key, fingerprint, customer_id, q.subtotal, q.offer_discount, q.coupon_discount, q.shipping,
                  q.cod_fee, q.total, q.coupon_code, q.payment, now))
    conn.executemany("INSERT INTO order_lines VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     [(order_id, n, l.sku, l.name, l.kind, l.qty, l.unit, l.offer, l.coupon, l.total, " · ".join(l.notes))
                      for n, l in enumerate(q.lines, 1)])
    if q.coupon_code:
        conn.execute("INSERT INTO coupon_redemptions VALUES (?, ?, ?)", (order_id, q.coupon_code, customer_id))


# --- small helpers ---------------------------------------------------------------------------------
def clean_coupon(code):
    """The code in capitals, at most 30 characters, or None. A malformed code ("BREW-15") is kept so the
    cart can say it does not exist, while still showing the price; it is never looked up."""
    if code in (None, ""):
        return None
    return str(code).strip().upper()[:30] or None


def clean_customer(customer_id):
    """Email addresses are not case sensitive: Asha@Example.com and asha@example.com are one customer,
    so a once-per-customer coupon cannot be used again by changing capitals or adding spaces."""
    return customer_id.strip().lower() if isinstance(customer_id, str) else None


def masked(customer_id):
    """as**@example.com or 98******10: enough for the customer to recognise, not enough to read."""
    name, at, domain = customer_id.partition("@")
    if at:
        return name[:2] + "*" * max(1, len(name) - 2) + "@" + domain
    return customer_id[:2] + "*" * max(1, len(customer_id) - 4) + customer_id[-2:]


def request_hash(customer_id, cart, code, payment):
    body = json.dumps([customer_id, sorted(cart), code, payment], separators=(",", ":"))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def new_order_id():
    return "ORD-" + uuid.uuid4().hex[:12].upper()
