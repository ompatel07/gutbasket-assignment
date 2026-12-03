"""Security: abuse, injection, tampering and leaks. Each test is an attack that must fail."""
import http.client
import json
import sys
import threading
import uuid
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote

import pytest

from shop import http as api
from shop.http import App, client_ip, make_handler, wsgi

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import dev_server  # noqa: E402


def call(app, method, url, body=None):
    return app.handle(method, url, json.dumps(body).encode() if body is not None else b"")


def order_body(customer="mallory@example.com", coupon=None, lines=(("CB-HZL-6", 2),), **extra):
    return {"customer_id": customer, "coupon": coupon, "lines": [{"sku": s, "qty": q} for s, q in lines],
            "idempotency_key": uuid.uuid4().hex, **extra}


# --- coupon abuse ---------------------------------------------------------------------------------
@pytest.mark.parametrize("again", ["MALLORY@example.com", "Mallory@Example.Com", "  mallory@example.com  "])
def test_once_per_customer_cannot_be_dodged_with_capitals_or_spaces(app, again):
    assert call(app, "POST", "/api/orders", order_body(coupon="BREW15"))[0] == 201
    status, body = call(app, "POST", "/api/orders", order_body(customer=again, coupon="BREW15"))
    assert status == 422 and body["error"]["code"] == "coupon_already_used"
    status, body = call(app, "POST", "/api/price", {**order_body(customer=again, coupon="BREW15")})
    assert body["problems"][0]["code"] == "coupon_already_used"  # the live cart says so before checkout


def test_a_malformed_code_is_explained_and_the_price_stays(app):
    status, body = call(app, "POST", "/api/price", {"lines": [{"sku": "CB-CLS-6", "qty": 1}], "coupon": "BREW-15 !"})
    assert status == 200 and body["problems"][0]["code"] == "coupon_unknown" and body["total_paise"] == 54_000
    status, body = call(app, "POST", "/api/orders", order_body(coupon="' OR 1=1 --"))
    assert status == 422 and body["error"]["code"] == "coupon_unknown"


# --- price tampering ----------------------------------------------------------------------------------
def test_prices_sent_by_the_client_are_ignored(app):
    lines = [{"sku": "CB-CLS-6", "qty": 1, "price": 1, "unit_paise": 1, "total_paise": 1}]
    body = {"lines": lines, "customer_id": "eve@example.com", "idempotency_key": uuid.uuid4().hex,
            "subtotal_paise": 1, "total_paise": 1, "offer_paise": 54_000}
    status, placed = call(app, "POST", "/api/orders", body)
    assert status == 201 and placed["order"]["total_paise"] == 54_000


def test_a_lower_expected_total_is_refused_not_charged(app):
    status, body = call(app, "POST", "/api/orders", order_body(lines=(("CB-CLS-6", 1),), expected_total_paise=100))
    assert status == 409 and body["error"]["code"] == "price_changed"
    assert app.db.conn().execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 0


# --- injection -------------------------------------------------------------------------------------------
NASTY = ["' OR 1=1 --", '" OR "', "NEAR(a b)", "*", "a* OR b*", "<script>alert(1)</script>", "\x00", "😀☕",
         "x" * 5000, "cold AND brew", "-", "IN-'", "IN-00%' --", "%", "_", "\\", "'); DROP TABLE products; --"]


@pytest.mark.parametrize("text", NASTY)
def test_hostile_search_text_never_breaks_the_api(app, text):
    status, body = call(app, "GET", "/api/products?q=" + quote(text))
    assert status == 200 and isinstance(body["items"], list)
    assert app.db.conn().execute("SELECT COUNT(*) FROM products").fetchone()[0] == 300


@pytest.mark.parametrize("text", ["' OR '1'='1", "CB-CLS-6' --", "../../etc/passwd", "%", "_", "*"])
def test_hostile_sku_and_order_ids_find_nothing(app, text):
    assert call(app, "GET", "/api/products?sku=" + quote(text))[0] == 404
    assert call(app, "GET", "/api/orders?id=" + quote(text))[0] == 404


def test_deeply_nested_json_is_a_bad_request_not_a_crash(app):
    assert app.handle("POST", "/api/price", b"[" * 5000 + b"]" * 5000) == (
        400, {"error": {"code": "bad_json", "message": "The request is not valid JSON."}})


# --- leaks -----------------------------------------------------------------------------------------------
def test_an_order_number_does_not_reveal_who_ordered(app):
    status, placed = call(app, "POST", "/api/orders", order_body(customer="private.person@example.com"))
    assert placed["order"]["customer_id"] == "pr************@example.com"
    fetched = call(app, "GET", f"/api/orders?id={placed['order']['id']}")[1]["order"]
    assert fetched["customer_id"] == "pr************@example.com" and "private" not in json.dumps(fetched)
    assert app.handle("GET", "/api/orders?id=" + placed["order"]["id"])[1]["order"]["total_paise"] == 1_07_900


def test_phone_numbers_are_masked_too():
    assert api.masked("9876543210") == "98******10"


def test_exact_stock_is_never_shown(app):
    item = call(app, "GET", "/api/products?sku=AC-GRND-01")[1]
    assert "stock" not in item and "6" not in json.dumps({k: v for k, v in item.items() if "stock" in k})
    assert item["low_stock"] is True and item["in_stock"] is True


def test_errors_reveal_nothing_inside(app, monkeypatch):
    monkeypatch.setattr(app.catalog, "categories", lambda: (_ for _ in ()).throw(RuntimeError("secret path C:/x")))
    status, body = call(app, "GET", "/api/categories")
    assert status == 500 and "secret" not in json.dumps(body)


# --- rate limits and who the visitor is -------------------------------------------------------------
def test_forwarded_for_is_only_believed_behind_a_proxy():
    assert client_ip("6.6.6.6", "1.2.3.4", trust_proxy=False) == "1.2.3.4"
    assert client_ip("6.6.6.6, 10.0.0.1", "1.2.3.4", trust_proxy=True) == "6.6.6.6"
    assert client_ip(None, None, trust_proxy=True) == "unknown"


def test_local_server_rate_limit_cannot_be_dodged_with_a_fake_header(tmp_path, monkeypatch):
    monkeypatch.setitem(api.LIMITS, "orders", 3)
    shop = App(tmp_path / "rl.db", seed_size=50, limit=True)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(shop))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        codes = []
        for i in range(5):
            conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=10)
            conn.request("POST", "/api/orders", json.dumps(order_body(customer=f"c{i}@x.com", lines=(("CB-CLS-6", 1),))),
                         {"content-type": "application/json", "x-forwarded-for": f"10.0.0.{i}"})
            codes.append(conn.getresponse().status)
        assert codes == [201, 201, 201, 429, 429]
    finally:
        srv.shutdown()


def test_vercel_wsgi_app_limits_each_real_visitor_separately(tmp_path, monkeypatch):
    monkeypatch.setitem(api.LIMITS, "orders", 1)
    app = wsgi(App(tmp_path / "w.db", seed_size=50, limit=True))
    statuses = []

    def post(ip):
        body = json.dumps(order_body(customer=f"{ip}@x.com", lines=(("CB-CLS-6", 1),))).encode()
        env = {"REQUEST_METHOD": "POST", "PATH_INFO": "/api/orders", "CONTENT_TYPE": "application/json",
               "CONTENT_LENGTH": str(len(body)), "wsgi.input": __import__("io").BytesIO(body), "HTTP_X_FORWARDED_FOR": ip,
               "REMOTE_ADDR": "10.0.0.1"}
        b"".join(app(env, lambda s, h: statuses.append(s[:3])))

    for ip in ["1.1.1.1", "1.1.1.1", "2.2.2.2"]:
        post(ip)
    assert statuses == ["201", "429", "201"]


def test_expensive_package_check_is_cached(app, monkeypatch):
    calls = []
    real = api.packages.check
    monkeypatch.setattr(api.packages, "check", lambda *a: calls.append(1) or real(*a))
    for _ in range(5):
        assert call(app, "GET", "/api/selfcheck")[0] == 200
    assert len(calls) == 1


# --- cross-site requests and the pages -----------------------------------------------------------------
@pytest.fixture
def site(app):
    srv = dev_server.Server(("127.0.0.1", 0), dev_server.handler_for(app, True))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_address[1]
    srv.shutdown()


def fetch(port, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request(method, path, body, headers or {})
    resp = conn.getresponse()
    return resp.status, {k.lower(): v for k, v in resp.getheaders()}, resp.read()


@pytest.mark.parametrize("kind", ["application/x-www-form-urlencoded", "text/plain", "multipart/form-data; boundary=x"])
def test_cross_site_forms_cannot_place_orders(site, kind):
    """A form on another site can send these types without asking the browser first; JSON needs CORS,
    which this API never grants, so checkout only accepts JSON."""
    status, headers, _ = fetch(site, "POST", "/api/orders", json.dumps(order_body()), {"content-type": kind})
    assert status == 415 and "access-control-allow-origin" not in headers


@pytest.mark.parametrize("path", ["/", "/app.js", "/api/health", "/api/products?q=x"])
def test_every_response_carries_the_security_headers(site, path):
    _, headers, _ = fetch(site, "GET", path)
    assert "script-src 'self'" in headers["content-security-policy"] and "frame-ancestors 'none'" in headers["content-security-policy"]
    assert headers["x-content-type-options"] == "nosniff" and headers["referrer-policy"] == "no-referrer"
    assert "python" not in headers.get("server", "").lower()


@pytest.mark.parametrize("path", ["/img/", "/../shop/db.py", "/%2e%2e/shop/db.py", "/..%2fshop%2fdb.py", "/.env",
                                  "/data/demo.db", "/../README.md"])
def test_no_folder_listings_and_nothing_outside_public(site, path):
    assert fetch(site, "GET", path)[0] == 404


def test_page_has_no_inline_script_or_style(site):
    _, _, page = fetch(site, "GET", "/")
    text = page.decode("utf-8")
    assert "<script>" not in text and "style=" not in text and "onclick" not in text
