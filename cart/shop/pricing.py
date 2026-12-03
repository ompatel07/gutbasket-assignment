"""Prices a cart. Pure functions: no database, no clock, no network, so it is fast and easy to test.

Order of work, the same for the live cart and for checkout:
1. clean the cart (known SKUs, sensible quantities, duplicates merged)
2. automatic offers, chosen by shop/deals.py: each unit gets at most one, the best mix for the customer.
   Packages bought as separate items get the package price this way (auto-bundling).
3. the coupon, on the units it is allowed to discount. A coupon that does not combine with offers is
   tried three ways (offers then coupon, offers only where they beat the coupon, coupon instead of any
   offer) and the cheapest valid result is charged. If the offers alone are cheaper still, the coupon
   is not used and the cart says so.
4. shipping and the cash-on-delivery fee
"""
from collections import Counter
from dataclasses import dataclass, field

from shop.deals import plan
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
    stock: int | None = None  # a package's stock is worked out from its components
    components: tuple = ()    # ((sku, qty), ...) for packages
    description: str = ""
    featured: bool = False
    rule: str | None = None   # packages: the rule that generated it, None if made by hand


@dataclass(frozen=True)
class Offer:
    """An automatic offer (no code). See shop/deals.py for what each kind does."""
    id: str
    label: str
    kind: str                     # "bxgy", "mix", "percent", or "package" (built from a package)
    skus: frozenset = frozenset()
    category: str | None = None   # covers every product in this category too
    buy: int = 0
    get: int = 0
    size: int = 0
    price: int = 0                # mix: the price of a set; package: the package price
    basis_points: int = 0
    parts: tuple = ()             # package: ((sku, qty), ...)
    starts_at: str | None = None
    ends_at: str | None = None

    def live(self, now):
        return (not self.starts_at or self.starts_at <= now) and (not self.ends_at or now <= self.ends_at)


@dataclass(frozen=True)
class Coupon:
    code: str
    kind: str                     # "percent" (value in basis points) or "flat" (value in paise)
    value: int
    max_discount: int | None
    order_above: int
    applies_kind: str             # "all", "category", "skus" or "bundles"
    applies_value: str
    combinable: bool              # False: only on units with no automatic offer, never on packages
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
    dealt: int = 0                # units that got an automatic offer
    packed: int = 0               # of those, units priced as part of a package
    packed_offer: int = 0         # the paise the package price took off those units
    notes: list = field(default_factory=list)

    @property
    def base(self):
        return self.unit * self.qty

    @property
    def total(self):
        return self.base - self.offer - self.coupon

    def note(self, text):
        if text not in self.notes:
            self.notes.append(text)


@dataclass
class Quote:
    lines: list
    payment: str
    coupon_code: str | None = None    # the coupon actually applied
    problems: list = field(default_factory=list)   # [{"code", "message"}]: the order cannot be placed as is
    notices: list = field(default_factory=list)    # [{"code", "message"}]: worth knowing, does not block
    deals: list = field(default_factory=list)      # [{"id", "label", "kind", "times", "saving_paise"}]
    exact: bool = True                             # False: the cart was too big for the full offer search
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
                       "offer_paise": l.offer, "coupon_paise": l.coupon, "total_paise": l.total, "dealt": l.dealt,
                       "notes": l.notes} for l in self.lines],
            "subtotal_paise": self.subtotal, "offer_paise": self.offer_discount, "coupon_paise": self.coupon_discount,
            "shipping_paise": self.shipping, "cod_fee_paise": self.cod_fee, "total_paise": self.total,
            "coupon_code": self.coupon_code, "payment": self.payment, "deals": self.deals,
            "problems": self.problems, "notices": self.notices,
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
def product_units(lines):
    """{sku: (qty, unit price, category)} for the planner. Packages bought as packages are left out:
    their price is already a deal."""
    return {l.sku: (l.qty, l.unit, l.category) for l in lines if l.kind == "product"}


def apply_uses(lines, uses):
    """Writes the planner's choice onto the lines, to the paise, and summarises it for the receipt."""
    by_sku = {l.sku: l for l in lines}
    summary = {}
    for use in uses:
        offer = use.offer
        for sku, n in use.take:
            by_sku[sku].dealt += n
            by_sku[sku].note(offer.label)
        if offer.kind == "bxgy":  # the cheapest units of the set are the free ones
            units = sorted((by_sku[sku].unit, sku) for sku, n in use.take for _ in range(n))
            for price, sku in units[:offer.get]:
                by_sku[sku].offer += price
        elif offer.kind == "percent":
            by_sku[use.take[0][0]].offer += use.saving
        else:  # package or mix: the saving is spread over the units in proportion to their price
            weights = [by_sku[sku].unit * n for sku, n in use.take]
            for (sku, n), part in zip(use.take, share(use.saving, weights)):
                by_sku[sku].offer += part
                if offer.kind == "package":
                    by_sku[sku].packed += n
                    by_sku[sku].packed_offer += part
        entry = summary.setdefault(offer.id, {"id": offer.id, "label": offer.label, "kind": offer.kind,
                                              "times": 0, "saving_paise": 0})
        entry["times"] += 1 if offer.kind != "percent" else use.take[0][1]
        entry["saving_paise"] += use.saving
    return sorted(summary.values(), key=lambda d: (-d["saving_paise"], d["id"]))


def priced(items, cart, planned, payment):
    """A quote with these offer uses applied and nothing else yet."""
    uses, exact = planned
    lines = build_lines(cart, items)
    q = Quote(lines, payment, exact=exact)
    q.deals = apply_uses(lines, uses)
    return q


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


def targets(coupon, line):
    if coupon.applies_kind == "category":
        return line.category == coupon.applies_value
    if coupon.applies_kind == "skus":
        return line.sku in coupon.applies_value.split(",")
    return True


def eligible_amount(coupon, line):
    """Paise of this line the coupon may discount."""
    if not targets(coupon, line):
        return 0
    if coupon.applies_kind == "bundles":  # packages, bought as packages or priced as one in the cart
        if not coupon.combinable:
            return 0
        return line.base - line.offer if line.kind == "bundle" else line.packed * line.unit - line.packed_offer
    if coupon.combinable:
        return line.base - line.offer
    if line.kind == "bundle":
        return 0  # "cannot be combined with any other offer": a package price is an offer
    return line.unit * (line.qty - line.dealt)  # only the units that got no automatic offer


def apply_coupon(lines, coupon):
    """Spread the discount over the eligible lines in proportion to their value, to the paise.
    Returns a problem (code, message) or None."""
    amounts = [eligible_amount(coupon, line) for line in lines]
    base = sum(amounts)
    if not base:
        return "coupon_not_applicable", f"{coupon.code} does not apply to the items in your cart."
    if coupon.kind == "percent":
        discount = percent_of(base, coupon.value)
        if coupon.max_discount is not None:
            discount = min(discount, coupon.max_discount)
    else:
        discount = min(coupon.value, base)
    for line, amount, part in zip(lines, amounts, share(discount, amounts)):
        if amount:
            line.coupon = part
            line.note(coupon.code)
    return None


def coupon_bonus(coupon, lines):
    """{sku: paise}: what this percentage coupon would take off one unit that has no offer."""
    if coupon.kind != "percent" or coupon.combinable or coupon.applies_kind == "bundles":
        return {}
    return {l.sku: percent_of(l.unit, coupon.value) for l in lines if l.kind == "product" and targets(coupon, l)}


def try_coupon(q, coupon, code):
    q.coupon_code = code
    problem = None
    if q.subtotal - q.offer_discount <= coupon.order_above:
        problem = ("coupon_minimum", f"{coupon.code} needs an order above ₹{coupon.order_above // 100:,}.")
    problem = problem or apply_coupon(q.lines, coupon)
    if problem:
        q.problems.append({"code": problem[0], "message": problem[1]})
    return q


def with_coupon(items, cart, offers, planned, plain, coupon, customer_uses, now, code):
    problem = coupon_problem(coupon, customer_uses, now)
    if problem:
        plain.coupon_code = code
        plain.problems.append({"code": problem[0], "message": problem[1]})
        return plain
    payment = plain.payment
    tries = [try_coupon(priced(items, cart, planned, payment), coupon, code)]      # offers, then the coupon
    if not coupon.combinable:
        bonus = coupon_bonus(coupon, plain.lines)
        if bonus:                                                                   # offers only where they beat it
            units = product_units(plain.lines)
            tries.append(try_coupon(priced(items, cart, plan(units, offers, bonus), payment), coupon, code))
        tries.append(try_coupon(priced(items, cart, ([], True), payment), coupon, code))  # the coupon, no offers
    good = [q for q in tries if not q.problems]
    if not good:
        return tries[0]
    best = min(good, key=to_pay)  # min keeps the first of equals: offers before the coupon alone
    if to_pay(best) < to_pay(plain):
        return best
    plain.notices.append({"code": "coupon_not_better",
                          "message": f"{coupon.code} would not lower your total: the offers in your cart already give a "
                                     "better price, so the coupon is not used and stays available."})
    return plain


def to_pay(q):
    """What the customer pays for the goods and shipping (a coupon can drop an order below free shipping)."""
    return q.goods + (0 if q.goods > FREE_SHIPPING_ABOVE else SHIPPING)


# --- 4. everything together ------------------------------------------------------------------------
def quote(items, cart, offers=(), coupon=None, customer_uses=0, now="", payment="prepaid", coupon_code=None):
    """The full price of a cart. Problems that block checkout (a coupon that cannot be used, cash on
    delivery above its limit) are listed in quote.problems rather than raised, so the live cart can
    still show a price while it explains."""
    if payment not in PAYMENTS:
        raise CartError("bad_payment", "Payment must be prepaid or cod.")
    live = [o for o in offers if o.live(now)]
    planned = plan(product_units(build_lines(cart, items)), live)
    q = priced(items, cart, planned, payment)
    if coupon_code:
        q = with_coupon(items, cart, live, planned, q, coupon, customer_uses, now, coupon_code)
    q.shipping = to_pay(q) - q.goods
    if payment == "cod":
        q.cod_fee = COD_FEE
        if q.total > COD_LIMIT:
            q.problems.append({"code": "cod_limit", "message": "Cash on delivery is available up to ₹2,000."})
    return q


def units_needed(lines, items):
    """{product sku: units} to take from stock: packages count as their components."""
    need = Counter()
    for line in lines:
        parts = items[line.sku].components if line.kind == "bundle" else ((line.sku, 1),)
        for sku, qty in parts:
            need[sku] += qty * line.qty
    return dict(need)
