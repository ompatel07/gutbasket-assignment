"""The JSON API and the real HTTP server."""
import http.client
import json
import threading
import uuid
from http.server import ThreadingHTTPServer

import pytest

from shop import http as api
from shop.http import App, make_handler


def call(app, method, url, body=None):
    return app.handle(method, url, json.dumps(body).encode() if body is not None else b"")


def cart(*lines):
    return [{"sku": s, "qty": q} for s, q in lines]


# --- catalog --------------------------------------------------------------------------------------
def test_health(app):
    assert call(app, "GET", "/api/health") == (200, {"ok": True})


def test_search_by_words_and_by_sku_prefix(app):
    status, body = call(app, "GET", "/api/products?q=cold brew")
    assert status == 200 and body["items"] and all("Cold Brew" in i["name"] for i in body["items"])
    status, body = call(app, "GET", "/api/products?q=IN-00")
    assert status == 200 and all(i["sku"].startswith("IN-00") for i in body["items"])


def test_paging_never_repeats_or_skips(app):
    seen, after = [], ""
    while True:
        status, body = call(app, "GET", f"/api/products?limit=50&after={after}")
        if not body["items"]:
            break
        seen += [i["sku"] for i in body["items"]]
        after = body["next"]
    assert len(seen) == len(set(seen)) == 300 and seen == sorted(seen)


def test_one_product_and_packages(app):
    status, body = call(app, "GET", "/api/products?sku=pk-starter")
    assert status == 200 and body["kind"] == "bundle" and len(body["components"]) == 3 and "stock" not in body
    assert call(app, "GET", "/api/products?sku=NOPE")[0] == 404
    status, body = call(app, "GET", "/api/bundles")
    assert status == 200 and any(i["sku"] == "PK-STARTER" for i in body["items"])


# --- cart and orders --------------------------------------------------------------------------------
def test_live_quote(app):
    status, body = call(app, "POST", "/api/price", {"lines": cart(("IN-100", 3), ("CB-CLS-6", 1)), "coupon": "brew15"})
    assert status == 200 and body["offer_paise"] == 24_900 and body["coupon_code"] == "BREW15" and body["coupon_paise"] > 0


def test_quote_explains_a_coupon_problem_but_still_prices(app):
    status, body = call(app, "POST", "/api/price", {"lines": cart(("IN-100", 1)), "coupon": "BREW15"})
    assert status == 200 and body["problems"][0]["code"] == "coupon_minimum" and body["total_paise"] > 0


def test_order_then_replay_then_fetch(app):
    req = {"customer_id": "asha@example.com", "lines": cart(("CB-CLS-6", 1)), "idempotency_key": uuid.uuid4().hex}
    status, body = call(app, "POST", "/api/orders", req)
    assert status == 201 and not body["replayed"]
    again_status, again = call(app, "POST", "/api/orders", req)
    assert again_status == 200 and again["replayed"] and again["order"]["id"] == body["order"]["id"]
    assert call(app, "GET", f"/api/orders?id={body['order']['id']}")[1]["order"]["total_paise"] == 54_000
    assert call(app, "GET", "/api/orders?id=ORD-NOPE")[0] == 404


@pytest.mark.parametrize("body, status, code", [
    ({"lines": []}, 400, "empty_cart"),
    ({"lines": cart(("NOPE-1", 1))}, 400, "unknown_sku"),
    ({"customer_id": "asha1", "lines": cart(("CB-CLS-6", 1)), "idempotency_key": "x" * 10, "coupon": "DIWALI10"}, 422, "coupon_expired"),
    ({"customer_id": "asha1", "lines": cart(("CB-CLS-6", 1)), "idempotency_key": "y" * 10, "expected_total_paise": 5}, 409, "price_changed"),
])
def test_error_statuses(app, body, status, code):
    url = "/api/orders" if "customer_id" in body else "/api/price"
    got_status, got = call(app, "POST", url, body)
    assert got_status == status and got["error"]["code"] == code


def test_bad_input_and_unknown_routes(app):
    assert app.handle("POST", "/api/price", b"{not json")[1]["error"]["code"] == "bad_json"
    assert app.handle("POST", "/api/price", b"[1]")[1]["error"]["code"] == "bad_json"
    assert app.handle("POST", "/api/price", b" " * (api.MAX_BODY + 1))[1]["error"]["code"] == "too_large"
    assert call(app, "GET", "/api/nothing")[0] == 404


def test_vercel_route_parameter(app):
    assert call(app, "GET", "/api/index?route=health") == (200, {"ok": True})


def test_unexpected_errors_reveal_nothing(app, monkeypatch):
    monkeypatch.setattr(app.orders, "price", lambda *a: 1 / 0)
    status, body = call(app, "POST", "/api/price", {"lines": cart(("CB-CLS-6", 1))})
    assert status == 500 and body["error"]["code"] == "server_error" and "division" not in json.dumps(body)


def test_rate_limit_is_stricter_for_checkout(tmp_path, monkeypatch):
    monkeypatch.setitem(api.LIMITS, "orders", 3)
    limited = App(tmp_path / "rl.db", seed_size=50, limit=True)
    req = {"customer_id": "asha1", "lines": cart(("CB-CLS-6", 1))}
    codes = [limited.handle("POST", "/api/orders", json.dumps({**req, "idempotency_key": uuid.uuid4().hex}).encode(), "9.9.9.9")[0]
             for _ in range(4)]
    assert codes == [201, 201, 201, 429]
    assert limited.handle("GET", "/api/health", b"", "9.9.9.9")[0] == 200  # browsing has its own allowance


# --- the real HTTP server ----------------------------------------------------------------------------
@pytest.fixture
def server(app):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(app))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_address[1]
    srv.shutdown()


def test_http_keep_alive_json_and_timing_header(server):
    conn = http.client.HTTPConnection("127.0.0.1", server, timeout=10)
    for _ in range(3):  # several requests on one connection
        conn.request("POST", "/api/price", json.dumps({"lines": cart(("CB-CLS-6", 1))}), {"content-type": "application/json"})
        resp = conn.getresponse()
        assert resp.status == 200 and json.loads(resp.read())["total_paise"] == 54_000
        assert resp.getheader("server-timing", "").startswith("app;dur=")


def test_http_refuses_non_json_and_huge_bodies(server):
    conn = http.client.HTTPConnection("127.0.0.1", server, timeout=10)
    conn.request("POST", "/api/price", "lines=1", {"content-type": "text/plain"})
    resp = conn.getresponse()
    assert resp.status == 415
    resp.read()
    conn = http.client.HTTPConnection("127.0.0.1", server, timeout=10)
    conn.request("POST", "/api/price", "x" * (api.MAX_BODY + 1), {"content-type": "application/json"})
    assert conn.getresponse().status == 413
