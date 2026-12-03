"""Prices a cart. Pure functions: no database, no clock, no network, so it is fast and easy to test.

Order of work, the same for the live cart and for checkout:
1. clean the cart (known SKUs, sensible quantities, duplicates merged)
2. automatic offers ("buy 2 get 1 free": the cheapest units of each set are free)
3. the coupon, on the lines it is allowed to discount
4. shipping and the cash-on-delivery fee
"""
from dataclasses import dataclass, field

from shop.money import percent_of, share

MAX_LINES = 50
MAX_QTY = 99
FREE_SHIPPING_ABOVE = 49_900   # kb-020: shipping is free above ₹499,
SHIPPING = 4_900               # otherwise ₹49
COD_LIMIT = 200_000            # cash on delivery up to ₹2,000,
COD_FEE = 4_000                # for a ₹40 fee
PAYMENTS = ("prepaid", "cod")


class CartError(Exception):
    """A problem the customer can act on. `code` is stable for programs, `message` is for people."""

    def __init__(self, code, message, **details):
        super().__init__(message)
        self.code, self.message, self.details = code, message, details


@dataclass(frozen=True)
class Item:
    """A product or a package, as the catalog returns it."""
    sku: str
    name: str
    kind: str                 # "product" or "bundle"
    category: str
    price: int                # paise
    mrp: int
    stock: int | None = None  # products only; a bundle's stock comes from its components
    components: tuple = ()    # ((sku, qty), ...) for bundles


@dataclass(frozen=True)
class Offer:
    """Buy `buy`, get `get` free, across these SKUs. The cheapest units of each set are the free ones."""
    id: str
    label: str
    buy: int
    get: int
    skus: frozenset


@dataclass(frozen=True)
class Coupon:
    code: str
    kind: str                     # "percent" (value in basis points) or "flat" (value in paise)
    value: int
    max_discount: int | None
    order_above: int
    applies_kind: str             # "all", "category", "skus" or "bundles"
    applies_value: str
    combinable: bool              # False: never on items that already have an offer or a package price
    starts_at: str | None
    ends_at: str | None
    max_uses: int | None
    used_count: int
    per_customer: int | None
    active: bool


@dataclass
class Line:
    sku: str
    name: str
    kind: str
    category: str
    qty: int
    unit: int
    offer: int = 0                # paise taken off by automatic offers
    coupon: int = 0               # paise taken off by the coupon
    notes: list = field(default_factory=list)

    @property
    def base(self):
        return self.unit * self.qty

    @property
    def total(self):
        return self.base - self.offer - self.coupon


@dataclass
class Quote:
    lines: list
    payment: str
    coupon_code: str | None = None
    problems: list = field(default_factory=list)   # [{"code", "message"}]: the order cannot be placed as is
    shipping: int = 0
    cod_fee: int = 0

    @property
    def subtotal(self):
        return sum(line.base for line in self.lines)

    @property
    def offer_discount(self):
        return sum(line.offer for line in self.lines)

    @property
    def coupon_discount(self):
        return sum(line.coupon for line in self.lines)

    @property
    def goods(self):
        return self.subtotal - self.offer_discount - self.coupon_discount

    @property
    def total(self):
        return self.goods + self.shipping + self.cod_fee

    def as_dict(self):
        return {
            "lines": [{"sku": l.sku, "name": l.name, "kind": l.kind, "qty": l.qty, "unit_paise": l.unit,
                       "offer_paise": l.offer, "coupon_paise": l.coupon, "total_paise": l.total, "notes": l.notes}
                      for l in self.lines],
            "subtotal_paise": self.subtotal, "offer_paise": self.offer_discount, "coupon_paise": self.coupon_discount,
            "shipping_paise": self.shipping, "cod_fee_paise": self.cod_fee, "total_paise": self.total,
            "coupon_code": self.coupon_code, "payment": self.payment, "problems": self.problems,
        }


# --- 1. the cart --------------------------------------------------------------------------------
def normalise(raw):
    """[(sku, qty)] from what the client sent: valid shapes only, duplicates merged, limits enforced."""
    if not isinstance(raw, list) or not raw:
        raise CartError("empty_cart", "The cart is empty.")
    merged = {}
    for entry in raw:
        if not isinstance(entry, dict):
            raise CartError("bad_line", "Each cart line needs a sku and a qty.")
        sku, qty = entry.get("sku"), entry.get("qty")
        if not isinstance(sku, str) or not sku.strip() or len(sku) > 40:
            raise CartError("bad_sku", "A cart line has no valid SKU.")
        if not isinstance(qty, int) or isinstance(qty, bool) or qty < 1:
            raise CartError("bad_qty", f"Quantity for {sku} must be a whole number of at least 1.", sku=sku)
        sku = sku.strip().upper()
        merged[sku] = merged.get(sku, 0) + qty
    if len(merged) > MAX_LINES:
        raise CartError("too_many_lines", f"A cart can hold up to {MAX_LINES} different items.")
    for sku, qty in merged.items():
        if qty > MAX_QTY:
            raise CartError("qty_limit", f"You can buy up to {MAX_QTY} of {sku} in one order.", sku=sku, max=MAX_QTY)
    return list(merged.items())


def build_lines(cart, items):
    missing = [sku for sku, _ in cart if sku not in items]
    if missing:
        raise CartError("unknown_sku", f"These items are not available: {', '.join(missing)}.", skus=missing)
    return [Line(sku, items[sku].name, items[sku].kind, items[sku].category, qty, items[sku].price) for sku, qty in cart]


# --- 2. automatic offers -------------------------------------------------------------------------
def apply_offer(lines, offer):
    """In every complete set of buy + get units, the cheapest `get` units are free. Packages are excluded:
    their price is already a deal."""
    units = [(line.unit, n) for n, line in enumerate(lines)
             if line.kind == "product" and line.sku in offer.skus for _ in range(line.qty)]
    units.sort(key=lambda unit: -unit[0])
    size = offer.buy + offer.get
    for start in range(0, len(units) - size + 1, size):
        for price, n in units[start + offer.buy:start + size]:
            lines[n].offer += price
            if offer.label not in lines[n].notes:
                lines[n].notes.append(offer.label)


# --- 3. the coupon -------------------------------------------------------------------------------
def coupon_problem(coupon, customer_uses, now):
    """Why this coupon cannot be used right now, as (code, message), or None."""
    if coupon is None or not coupon.active:
        return "coupon_unknown", "This coupon code does not exist."
    if coupon.starts_at and now < coupon.starts_at:
        return "coupon_not_started", f"{coupon.code} is not active yet."
    if coupon.ends_at and now > coupon.ends_at:
        return "coupon_expired", f"{coupon.code} has expired."
    if coupon.max_uses is not None and coupon.used_count >= coupon.max_uses:
        return "coupon_used_up", f"{coupon.code} has been fully used."
    if coupon.per_customer is not None and customer_uses >= coupon.per_customer:
        return "coupon_already_used", f"You have already used {coupon.code}."
    return None


def coupon_applies(coupon, line):
    if coupon.applies_kind == "bundles" and line.kind != "bundle":
        return False
    if coupon.applies_kind == "category" and line.category != coupon.applies_value:
        return False
    if coupon.applies_kind == "skus" and line.sku not in coupon.applies_value.split(","):
        return False
    if not coupon.combinable and (line.kind == "bundle" or line.offer):
        return False  # "cannot be combined with any other offer"
    return True


def apply_coupon(lines, coupon):
    """Spread the discount over the eligible lines in proportion to their value, to the paise.
    Returns a problem (code, message) or None."""
    eligible = [line for line in lines if coupon_applies(coupon, line)]
    base = sum(line.base - line.offer for line in eligible)
    if not base:
        return "coupon_not_applicable", f"{coupon.code} does not apply to the items in your cart."
    if coupon.kind == "percent":
        discount = percent_of(base, coupon.value)
        if coupon.max_discount is not None:
            discount = min(discount, coupon.max_discount)
    else:
        discount = min(coupon.value, base)
    for line, part in zip(eligible, share(discount, [line.base - line.offer for line in eligible])):
        line.coupon = part
        line.notes.append(coupon.code)
    return None


# --- 4. everything together ------------------------------------------------------------------------
def quote(items, cart, offers=(), coupon=None, customer_uses=0, now="", payment="prepaid", coupon_code=None):
    """The full price of a cart. Problems that block checkout (a coupon that cannot be used, cash on
    delivery above its limit) are listed in quote.problems rather than raised, so the live cart can
    still show a price while it explains."""
    if payment not in PAYMENTS:
        raise CartError("bad_payment", "Payment must be prepaid or cod.")
    q = Quote(build_lines(cart, items), payment)
    for offer in offers:
        apply_offer(q.lines, offer)
    if coupon_code:
        q.coupon_code = coupon_code
        problem = coupon_problem(coupon, customer_uses, now)
        if not problem and q.subtotal - q.offer_discount <= coupon.order_above:
            problem = ("coupon_minimum", f"{coupon.code} needs an order above ₹{coupon.order_above // 100:,}.")
        problem = problem or apply_coupon(q.lines, coupon)
        if problem:
            q.problems.append({"code": problem[0], "message": problem[1]})
    q.shipping = 0 if q.goods > FREE_SHIPPING_ABOVE else SHIPPING
    if payment == "cod":
        q.cod_fee = COD_FEE
        if q.total > COD_LIMIT:
            q.problems.append({"code": "cod_limit", "message": "Cash on delivery is available up to ₹2,000."})
    return q


def units_needed(lines, items):
    """{product sku: units} to take from stock: packages count as their components."""
    need = {}
    for line in lines:
        parts = items[line.sku].components if line.kind == "bundle" else ((line.sku, 1),)
        for sku, qty in parts:
            need[sku] = need.get(sku, 0) + qty * line.qty
    return need
