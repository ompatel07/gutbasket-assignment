"""The JSON API and the real HTTP server."""
import http.client
import json
import threading
import time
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
    featured = call(app, "GET", "/api/products")[1]["featured"]
    assert len(seen) == len(set(seen)) == 300 - len(featured) and seen == sorted(seen)
    assert not set(seen) & {i["sku"] for i in featured}  # the shop's own range is listed once, first


def test_categories_and_category_pages(app):
    status, body = call(app, "GET", "/api/categories")
    ids = [c["id"] for c in body["items"]]
    assert status == 200 and ids[:5] == ["cold-brew", "beans", "instant", "brewers", "accessories"]
    assert sum(c["count"] for c in body["items"]) == 300
    status, body = call(app, "GET", "/api/products?category=beans&limit=5")
    assert {i["category"] for i in body["featured"] + body["items"]} == {"beans"} and len(body["featured"]) == 7


def test_search_shows_own_range_and_packages_first(app):
    status, body = call(app, "GET", "/api/products?q=hazelnut")
    assert [i["sku"] for i in body["featured"]] == ["CB-HZL-6", "IN-HZL-100"]
    assert any(p["sku"] == "PK-DUO" for p in call(app, "GET", "/api/products?q=duo")[1]["packages"])
    assert call(app, "GET", "/api/products?q=hazelnut&after=CB-000001")[1].get("featured") is None


def test_product_page_lists_its_packages_and_offers(app):
    status, body = call(app, "GET", "/api/products?sku=bn-med-250")
    assert {p["sku"] for p in body["packages"]} >= {"PK-STARTER"} and len(body["packages"]) >= 5  # + 4 kits + trio
    assert [o["id"] for o in body["offers"]] == ["BEANS-FEST"]
    status, body = call(app, "GET", "/api/products?sku=PK-DUO")
    assert [c["name"] for c in body["components"]] == ["Classic Cold Brew (6 × 200 ml)", "Hazelnut Cold Brew (6 × 200 ml)"]


def test_offers_running_and_coming_up(app):
    status, body = call(app, "GET", "/api/offers")
    assert {o["id"] for o in body["live"]} == {"B2G1-INSTANT", "CB-ANY3", "BEANS-FEST"}
    assert [o["id"] for o in body["upcoming"]] == ["GEAR-FEST"]  # the Monsoon Sale has ended: not listed
    assert "IN-100" in next(o for o in body["live"] if o["id"] == "B2G1-INSTANT")["skus"]


def test_quote_suggests_completing_a_package(app):
    status, body = call(app, "POST", "/api/price", {"lines": cart(("CB-HZL-6", 1))})
    duo = next(s for s in body["suggestions"] if s["sku"] == "PK-DUO")
    assert duo["missing"] == [{"sku": "CB-CLS-6", "name": "Classic Cold Brew (6 × 200 ml)", "qty": 1, "price_paise": 54_000,
                              "category": "cold-brew"}]


def test_scenarios_and_selfcheck_endpoints(app):
    status, body = call(app, "GET", "/api/scenarios")
    assert status == 200 and len(body["items"]) >= 25 and body["items"][0]["lines"][0] == {"sku": "IN-100", "qty": 3}
    status, body = call(app, "GET", "/api/selfcheck")
    assert status == 200 and body["packages"]["problems"] == [] and body["packages"]["checked"] >= 14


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
        assert resp.getheader("x-shop-copy") and len(resp.getheader("x-shop-copy")) == 8


def test_overload_gets_a_quick_busy_answer_not_a_long_wait(app, monkeypatch):
    """One worker, a request that takes 1 s, and two more arriving meanwhile: one waits its turn, the
    other gives up after 0.3 s with 503 and a Retry-After, instead of piling onto the server."""
    real = app.handle
    monkeypatch.setattr(app, "handle", lambda *a: (time.sleep(1), real(*a))[1])
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(app, workers=1, queue_seconds=0.3))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    results = []

    def get(delay):
        time.sleep(delay)
        conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=10)
        started = time.perf_counter()
        conn.request("GET", "/api/health")
        resp = conn.getresponse()
        results.append((resp.status, resp.getheader("retry-after"), time.perf_counter() - started))
        resp.read()

    threads = [threading.Thread(target=get, args=(d,)) for d in (0, 0.1)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    srv.shutdown()
    busy = [r for r in results if r[0] == 503]
    assert sorted(r[0] for r in results) == [200, 503] and busy[0][1] == "1" and busy[0][2] < 0.8


def test_http_refuses_non_json_and_huge_bodies(server):
    conn = http.client.HTTPConnection("127.0.0.1", server, timeout=10)
    conn.request("POST", "/api/price", "lines=1", {"content-type": "text/plain"})
    resp = conn.getresponse()
    assert resp.status == 415
    resp.read()
    conn = http.client.HTTPConnection("127.0.0.1", server, timeout=10)
    conn.request("POST", "/api/price", "x" * (api.MAX_BODY + 1), {"content-type": "application/json"})
    assert conn.getresponse().status == 413
