"""Checkout correctness, including many customers at the same moment (real threads, one database)."""
import threading
import uuid

import pytest

from shop.pricing import CartError


def key():
    return uuid.uuid4().hex


def stock(conn, sku):
    return conn.execute("SELECT stock FROM products WHERE sku = ?", (sku,)).fetchone()[0]


def set_stock(conn, sku, n):
    conn.execute("UPDATE products SET stock = ? WHERE sku = ?", (n, sku))


def at_once(n, fn):
    """Runs fn(i) in n threads released together; returns [(result or None, error code or None)]."""
    gate, results = threading.Barrier(n), [None] * n

    def run(i):
        gate.wait()
        try:
            results[i] = (fn(i), None)
        except CartError as e:
            results[i] = (None, e.code)

    threads = [threading.Thread(target=run, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results


def order(app, customer="asha@example.com", lines=(("CB-CLS-6", 1),), coupon=None, payment="prepaid", k=None, expected=None):
    return app.orders.place(customer, [{"sku": s, "qty": q} for s, q in lines], coupon, payment, k or key(), expected)


# --- single orders -----------------------------------------------------------------------------------
def test_order_is_saved_with_the_server_price(app, conn):
    before = stock(conn, "CB-CLS-6")
    placed, replayed = order(app, lines=(("CB-CLS-6", 2), ("IN-100", 3)), coupon="BREW15")
    assert not replayed and placed["status"] == "placed" and stock(conn, "CB-CLS-6") == before - 2
    assert placed["total_paise"] == sum(l["total_paise"] for l in placed["lines"]) + placed["shipping_paise"]
    assert placed["coupon_code"] == "BREW15" and placed["offer_paise"] == 24_900


def test_package_takes_component_stock(app, conn):
    before = {s: stock(conn, s) for s in ("BN-MED-250", "IN-100", "CB-CLS-6")}
    order(app, lines=(("PK-STARTER", 2),))
    assert {s: stock(conn, s) for s in before} == {s: n - 2 for s, n in before.items()}


def test_failed_checkout_changes_nothing(app, conn):
    set_stock(conn, "IN-100", 1)
    before = stock(conn, "CB-CLS-6")
    with pytest.raises(CartError) as e:
        order(app, lines=(("CB-CLS-6", 1), ("IN-100", 2)))
    assert e.value.code == "out_of_stock" and e.value.details == {"sku": "IN-100", "available": 1}
    assert stock(conn, "CB-CLS-6") == before and conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 0


def test_client_total_is_only_compared_never_trusted(app):
    with pytest.raises(CartError) as e:
        order(app, expected=1)
    assert e.value.code == "price_changed" and e.value.details["quote"]["total_paise"] == 54_000
    assert order(app, expected=54_000)[0]["total_paise"] == 54_000


@pytest.mark.parametrize("coupon, code", [("NOSUCH", "coupon_unknown"), ("DIWALI10", "coupon_expired"),
                                          ("BREW15X!", "coupon_unknown")])
def test_bad_coupon_blocks_the_order(app, conn, coupon, code):
    before = stock(conn, "CB-CLS-6")
    with pytest.raises(CartError) as e:
        order(app, coupon=coupon)
    assert e.value.code == code and stock(conn, "CB-CLS-6") == before


def test_cash_on_delivery_limit_blocks_the_order(app):
    with pytest.raises(CartError) as e:
        order(app, lines=(("CB-CLS-6", 4),), payment="cod")
    assert e.value.code == "cod_limit"


@pytest.mark.parametrize("customer, k, code", [("", "k" * 10, "bad_customer"), ("a b c", "k" * 10, "bad_customer"),
                                               ("asha", "short", "bad_idempotency_key")])
def test_customer_and_key_are_validated(app, customer, k, code):
    with pytest.raises(CartError) as e:
        app.orders.place(customer, [{"sku": "CB-CLS-6", "qty": 1}], None, "prepaid", k)
    assert e.value.code == code


# --- idempotency ------------------------------------------------------------------------------------
def test_retry_returns_the_same_order(app, conn):
    k = key()
    first, again = order(app, k=k), order(app, k=k)
    assert first[0]["id"] == again[0]["id"] and again[1] is True
    assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 1


def test_same_key_with_a_different_cart_is_refused(app):
    k = key()
    order(app, k=k)
    with pytest.raises(CartError) as e:
        order(app, lines=(("CB-CLS-6", 2),), k=k)
    assert e.value.code == "idempotency_key_reused"


# --- many customers at the same moment ---------------------------------------------------------------
def test_last_units_are_never_oversold(app, conn):
    set_stock(conn, "CB-CLS-6", 10)
    results = at_once(50, lambda i: order(app, customer=f"cust{i}"))
    assert sum(r is not None for r, _ in results) == 10
    assert {e for _, e in results if e} == {"out_of_stock"} and stock(conn, "CB-CLS-6") == 0


def test_package_and_single_buyers_share_component_stock_safely(app, conn):
    set_stock(conn, "IN-100", 7)
    results = at_once(30, lambda i: order(app, customer=f"c{i}", lines=(("PK-STARTER",  1),) if i % 2 else (("IN-100", 1),)))
    sold = sum(r is not None for r, _ in results)
    assert sold == 7 and stock(conn, "IN-100") == 0


def test_limited_coupon_is_never_over_used(app, conn):
    conn.execute("UPDATE coupons SET max_uses = 5, per_customer = NULL WHERE code = 'LAUNCH50'")
    results = at_once(30, lambda i: order(app, customer=f"buyer{i}", coupon="LAUNCH50"))
    assert sum(r is not None for r, _ in results) == 5
    assert conn.execute("SELECT used_count FROM coupons WHERE code = 'LAUNCH50'").fetchone()[0] == 5
    assert conn.execute("SELECT COUNT(*) FROM coupon_redemptions WHERE code = 'LAUNCH50'").fetchone()[0] == 5


def test_once_per_customer_holds_even_when_sent_ten_times_at_once(app, conn):
    results = at_once(10, lambda i: order(app, customer="same@example.com", coupon="BREW15"))
    assert sum(r is not None for r, _ in results) == 1
    assert {e for _, e in results if e} == {"coupon_already_used"}


def test_items_that_form_a_package_share_stock_safely_at_checkout(app, conn):
    set_stock(conn, "CB-HZL-6", 7)
    results = at_once(30, lambda i: order(app, customer=f"duo{i}", lines=(("CB-CLS-6", 1), ("CB-HZL-6", 1))))
    placed = [r[0] for r, _ in results if r]
    assert len(placed) == 7 and stock(conn, "CB-HZL-6") == 0
    assert {o["total_paise"] for o in placed} == {1_05_000}  # every one got the Cold Brew Duo price


def test_the_receipt_says_which_offers_applied(app):
    placed, _ = order(app, lines=(("CB-CLS-6", 1), ("CB-HZL-6", 1), ("IN-100", 3)), coupon="FLAT100")
    notes = {l["sku"]: l["notes"] for l in placed["lines"]}
    assert notes["CB-CLS-6"] == "Package price: Cold Brew Duo · FLAT100"
    assert notes["IN-100"] == "Buy 2 get 1 free on 100 g instant jars · FLAT100"


def test_a_coupon_that_would_not_help_is_not_used_up(app, conn):
    placed, _ = order(app, customer="mira@example.com", lines=(("CB-HZL-6", 3),), coupon="BREW15")
    assert placed["coupon_code"] is None and placed["total_paise"] == 1_49_900
    assert conn.execute("SELECT COUNT(*) FROM coupon_redemptions WHERE customer_id = 'mira@example.com'").fetchone()[0] == 0
    placed, _ = order(app, customer="mira@example.com", lines=(("CB-HZL-6", 2),), coupon="BREW15")
    assert placed["coupon_code"] == "BREW15"  # still available for an order where it helps


def test_double_clicked_checkout_creates_one_order(app, conn):
    k = key()
    results = at_once(20, lambda i: order(app, k=k))
    ids = {r[0]["id"] for r, _ in results}
    assert len(ids) == 1 and sum(not r[1] for r, _ in results) == 1
    assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 1
