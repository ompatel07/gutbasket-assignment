"""The Vercel entry point (api/index.py) and the WSGI app it exposes, served by a real WSGI server."""
import http.client
import importlib.util
import io
import json
import threading
from pathlib import Path
from wsgiref.simple_server import WSGIRequestHandler, make_server

import pytest

from shop import http as api
from shop.db import Database
from shop.http import App, wsgi
from shop.seed import seed

ENTRY = Path(__file__).resolve().parent.parent / "api" / "index.py"


class Quiet(WSGIRequestHandler):
    def log_message(self, *args):
        pass


@pytest.fixture
def server(app):
    srv = make_server("127.0.0.1", 0, wsgi(app), handler_class=Quiet)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_address[1]
    srv.shutdown()


def request(port, method, path, body=None, kind="application/json"):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    headers = {"content-type": kind} if body is not None else {}
    conn.request(method, path, body, headers)
    resp = conn.getresponse()
    return resp.status, resp, json.loads(resp.read() or b"{}")


def test_entry_point_exposes_a_wsgi_app_and_nothing_vercel_could_mistake(tmp_path, monkeypatch):
    """Vercel calls a top-level `app` as a WSGI or ASGI application. The first version had the shop
    object in `app`, so every request failed on Vercel while everything worked locally."""
    monkeypatch.setenv("CART_DB", str(tmp_path / "vercel.db"))
    monkeypatch.setenv("CATALOG_SIZE", "300")
    spec = importlib.util.spec_from_file_location("vercel_entry", ENTRY)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert callable(module.app) and not isinstance(module.app, App) and not hasattr(module, "handler")
    statuses = []
    environ = {"REQUEST_METHOD": "GET", "PATH_INFO": "/api/index", "QUERY_STRING": "route=categories",
               "wsgi.input": io.BytesIO(b""), "REMOTE_ADDR": "1.2.3.4"}
    body = b"".join(module.app(environ, lambda status, headers: statuses.append(status)))
    assert statuses == ["200 OK"] and len(json.loads(body)["items"]) == 5


def test_wsgi_serves_both_url_styles(server):
    assert request(server, "GET", "/api/health")[0] == 200
    status, _, body = request(server, "GET", "/api/index?route=products&q=hazelnut")  # Vercel's rewrite
    assert status == 200 and [i["sku"] for i in body["featured"]] == ["CB-HZL-6", "IN-HZL-100"]


def test_wsgi_prices_and_places_orders(server):
    cart = {"lines": [{"sku": "CB-CLS-6", "qty": 1}, {"sku": "CB-HZL-6", "qty": 1}]}
    status, resp, body = request(server, "POST", "/api/price", json.dumps(cart))
    assert status == 200 and body["total_paise"] == 1_05_000 and resp.getheader("server-timing").startswith("app;dur=")
    order = {**cart, "customer_id": "wsgi@example.com", "idempotency_key": "wsgi-key-123456"}
    first = request(server, "POST", "/api/orders", json.dumps(order))
    again = request(server, "POST", "/api/orders", json.dumps(order))
    assert (first[0], again[0]) == (201, 200) and first[2]["order"]["id"] == again[2]["order"]["id"]


def test_every_answer_names_the_server_copy(server, app):
    """On Vercel each copy has its own demo database; the test page uses this to explain results."""
    assert request(server, "GET", "/api/health")[1].getheader("x-shop-copy") == app.copy
    assert len(app.copy) == 8 and App.__init__  # a fresh random id per running copy


def test_wsgi_refuses_bad_requests(server):
    assert request(server, "POST", "/api/price", "lines=1", kind="text/plain")[0] == 415
    assert request(server, "POST", "/api/price", "x" * (api.MAX_BODY + 1))[0] == 413
    assert request(server, "PUT", "/api/price", "{}")[0] == 405
    assert request(server, "POST", "/api/price", "{not json")[2]["error"]["code"] == "bad_json"


def test_catalog_reads_may_be_cached_by_the_cdn_carts_and_orders_never(server):
    _, resp, _ = request(server, "GET", "/api/products?sku=CB-CLS-6")
    assert "s-maxage=30" in resp.getheader("cache-control") and "max-age=0" in resp.getheader("cache-control")
    _, resp, _ = request(server, "GET", "/api/index?route=offers")
    assert "s-maxage" in resp.getheader("cache-control")
    for method, path, body in [("POST", "/api/price", json.dumps({"lines": [{"sku": "CB-CLS-6", "qty": 1}]})),
                               ("GET", "/api/orders?id=ORD-NOPE", None), ("GET", "/api/selfcheck", None),
                               ("GET", "/api/products?sku=NOPE", None)]:
        assert request(server, method, path, body)[1].getheader("cache-control") == "no-store", path


def test_search_still_works_on_sqlite_without_full_text_search(tmp_path):
    db = Database(tmp_path / "plain.db", fts="CREATE VIRTUAL TABLE product_search USING no_such_module (sku)")
    assert db.fts is False
    seed(db, 300)
    shop = App(tmp_path / "plain.db", limit=False)
    shop.db.fts = False  # the same file opened again: keep the fallback
    status, body = shop.handle("GET", "/api/products?q=hazelnut")
    assert status == 200 and [i["sku"] for i in body["featured"]] == ["CB-HZL-6", "IN-HZL-100"]
    assert all("Hazelnut" in i["name"] for i in body["items"])
    assert shop.handle("GET", "/api/products?q=french press")[1]["featured"][0]["sku"] == "GR-FRP-350"
