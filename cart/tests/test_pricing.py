"""The pricing engine on its own: no database, every rule checked to the paise."""
import pytest

from shop.money import percent_of, rupees, share
from shop.pricing import (COD_FEE, SHIPPING, CartError, Coupon, Item, Offer, apply_offer, normalise, quote,
                          units_needed)

ITEMS = {
    "CB-CLS-6": Item("CB-CLS-6", "Classic 6", "product", "cold-brew", 54_000, 60_000, 100),
    "BN-MED-250": Item("BN-MED-250", "Medium beans", "product", "beans", 39_900, 39_900, 100),
    "IN-100": Item("IN-100", "Instant jar", "product", "instant", 24_900, 24_900, 100),
    "IN-CHEAP": Item("IN-CHEAP", "Cheaper jar", "product", "instant", 19_900, 19_900, 100),
    "PK-STARTER": Item("PK-STARTER", "Starter", "bundle", "bundle", 99_900, 1_18_800, 10,
                       (("BN-MED-250", 1), ("IN-100", 1), ("CB-CLS-6", 1))),
}
B2G1 = Offer("B2G1", "Buy 2 get 1 free", 2, 1, frozenset({"IN-100", "IN-CHEAP"}))
NOW = "2026-12-03T10:00:00Z"


def coupon(**kw):
    base = dict(code="TEST", kind="percent", value=1500, max_discount=None, order_above=0, applies_kind="all",
                applies_value="", combinable=False, starts_at=None, ends_at=None, max_uses=None, used_count=0,
                per_customer=None, active=True)
    return Coupon(**{**base, **kw})


def price(cart, c=None, uses=0, payment="prepaid", offers=(B2G1,)):
    return quote(ITEMS, normalise([{"sku": s, "qty": q} for s, q in cart]), offers, c, uses, NOW, payment,
                 c.code if c else None)


# --- money -----------------------------------------------------------------------------------------
def test_percent_rounds_half_up_in_paise():
    assert percent_of(99_900, 1500) == 14_985 and percent_of(1, 5000) == 1 and percent_of(3, 1500) == 0


@pytest.mark.parametrize("total, weights", [(100, [1, 1, 1]), (14_985, [54_000, 39_900, 7]), (0, [5, 5]), (7, [0, 0, 1])])
def test_share_always_adds_up_exactly(total, weights):
    parts = share(total, weights)
    assert sum(parts) == total and all(p >= 0 for p in parts)


def test_rupees_for_people():
    assert rupees(54_000) == "₹540" and rupees(1_23_450) == "₹1,234.50"


# --- the cart ----------------------------------------------------------------------------------------
def test_duplicates_merge_and_skus_are_normalised():
    assert normalise([{"sku": " cb-cls-6 ", "qty": 1}, {"sku": "CB-CLS-6", "qty": 2}]) == [("CB-CLS-6", 3)]


@pytest.mark.parametrize("raw, code", [
    ([], "empty_cart"), (None, "empty_cart"), (["x"], "bad_line"), ([{"sku": "", "qty": 1}], "bad_sku"),
    ([{"sku": "A", "qty": 0}], "bad_qty"), ([{"sku": "A", "qty": 1.5}], "bad_qty"), ([{"sku": "A", "qty": True}], "bad_qty"),
    ([{"sku": "A", "qty": 100}], "qty_limit"), ([{"sku": f"S{i}", "qty": 1} for i in range(51)], "too_many_lines"),
    ([{"sku": "A", "qty": 60}, {"sku": "a", "qty": 60}], "qty_limit"),
])
def test_bad_carts_are_refused_with_a_clear_code(raw, code):
    with pytest.raises(CartError) as e:
        normalise(raw)
    assert e.value.code == code


def test_unknown_sku_is_named():
    with pytest.raises(CartError) as e:
        price([("NOPE-1", 1)])
    assert e.value.code == "unknown_sku" and e.value.details["skus"] == ["NOPE-1"]


# --- offers ------------------------------------------------------------------------------------------
def test_buy_2_get_1_makes_the_cheapest_jar_free():
    q = price([("IN-100", 2), ("IN-CHEAP", 1)])
    assert q.offer_discount == 19_900


def test_buy_2_get_1_counts_complete_sets_only():
    assert price([("IN-100", 2)]).offer_discount == 0
    assert price([("IN-100", 5)]).offer_discount == 24_900
    assert price([("IN-100", 6)]).offer_discount == 2 * 24_900


def test_packages_never_get_the_multi_buy_offer():
    offer = Offer("X", "x", 1, 1, frozenset({"PK-STARTER"}))
    lines = price([("PK-STARTER", 2)], offers=()).lines
    apply_offer(lines, offer)
    assert lines[0].offer == 0


# --- coupons -----------------------------------------------------------------------------------------
def test_brew15_takes_15_percent_off():
    q = price([("CB-CLS-6", 1)], coupon(code="BREW15", order_above=49_900))
    assert q.coupon_discount == 8_100 and not q.problems


def test_coupon_needs_an_order_above_its_minimum():
    q = price([("IN-100", 1)], coupon(order_above=49_900))
    assert q.problems[0]["code"] == "coupon_minimum" and q.coupon_discount == 0


def test_non_combinable_coupon_skips_items_on_offer_and_packages():
    q = price([("IN-100", 3), ("BN-MED-250", 1), ("PK-STARTER", 1)], coupon())
    by_sku = {l.sku: l for l in q.lines}
    assert by_sku["IN-100"].coupon == 0 and by_sku["PK-STARTER"].coupon == 0 and by_sku["BN-MED-250"].coupon == 5_985


def test_cart_with_only_offer_items_says_the_coupon_does_not_apply():
    q = price([("IN-100", 3)], coupon())
    assert q.problems[0]["code"] == "coupon_not_applicable"


def test_combinable_coupon_applies_after_the_offer():
    q = price([("IN-100", 3)], coupon(combinable=True, kind="flat", value=10_000))
    assert q.offer_discount == 24_900 and q.coupon_discount == 10_000


def test_percent_coupon_respects_its_cap():
    q = price([("CB-CLS-6", 5)], coupon(value=5000, max_discount=30_000))
    assert q.coupon_discount == 30_000


def test_flat_coupon_never_exceeds_the_eligible_amount():
    q = price([("IN-CHEAP", 1)], coupon(kind="flat", value=50_000))
    assert q.coupon_discount == 19_900 and q.goods == 0 and q.total == SHIPPING


@pytest.mark.parametrize("kind, value, sku, applies", [
    ("bundles", "", "PK-STARTER", True), ("bundles", "", "CB-CLS-6", False),
    ("category", "beans", "BN-MED-250", True), ("category", "beans", "CB-CLS-6", False),
    ("skus", "CB-CLS-6,IN-100", "CB-CLS-6", True), ("skus", "CB-CLS-6,IN-100", "BN-MED-250", False),
])
def test_coupon_targets(kind, value, sku, applies):
    q = price([(sku, 1)], coupon(applies_kind=kind, applies_value=value, combinable=True))
    assert (q.coupon_discount > 0) is applies


def test_coupon_discount_is_spread_over_lines_to_the_paise():
    q = price([("CB-CLS-6", 1), ("BN-MED-250", 1)], coupon(kind="flat", value=10_001))
    assert sum(l.coupon for l in q.lines) == 10_001 and all(l.coupon > 0 for l in q.lines)


@pytest.mark.parametrize("change, code", [
    (dict(active=False), "coupon_unknown"), (dict(starts_at="2027-01-01T00:00:00Z"), "coupon_not_started"),
    (dict(ends_at="2026-01-01T00:00:00Z"), "coupon_expired"), (dict(max_uses=100, used_count=100), "coupon_used_up"),
])
def test_coupon_windows_and_limits(change, code):
    assert price([("CB-CLS-6", 1)], coupon(**change)).problems[0]["code"] == code


def test_once_per_customer():
    assert price([("CB-CLS-6", 1)], coupon(per_customer=1), uses=1).problems[0]["code"] == "coupon_already_used"
    assert not price([("CB-CLS-6", 1)], coupon(per_customer=1), uses=0).problems


def test_unknown_coupon_still_prices_the_cart():
    q = quote(ITEMS, [("CB-CLS-6", 1)], (), None, 0, NOW, "prepaid", "NOSUCH")
    assert q.problems[0]["code"] == "coupon_unknown" and q.total == 54_000


# --- shipping, cash on delivery, packages -----------------------------------------------------------
def test_shipping_is_free_only_above_499():
    assert price([("IN-100", 1)]).shipping == SHIPPING
    assert price([("CB-CLS-6", 1)]).shipping == 0


def test_cash_on_delivery_fee_and_limit():
    assert price([("CB-CLS-6", 1)], payment="cod").cod_fee == COD_FEE
    assert price([("CB-CLS-6", 4)], payment="cod").problems[0]["code"] == "cod_limit"


def test_unknown_payment_is_refused():
    with pytest.raises(CartError):
        price([("CB-CLS-6", 1)], payment="bitcoin")


def test_package_takes_stock_from_each_component():
    q = price([("PK-STARTER", 2), ("CB-CLS-6", 1)])
    assert units_needed(q.lines, ITEMS) == {"BN-MED-250": 2, "IN-100": 2, "CB-CLS-6": 3}


def test_totals_add_up():
    q = price([("PK-STARTER", 1), ("IN-100", 3), ("BN-MED-250", 2)], coupon(kind="flat", value=5_000), payment="cod")
    assert q.total == q.subtotal - q.offer_discount - q.coupon_discount + q.shipping + q.cod_fee
    assert sum(l.total for l in q.lines) == q.goods
