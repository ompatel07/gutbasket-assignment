"""The JSON API, shared by the local server and Vercel.

    GET  /api/health
    GET  /api/categories                          the shop's menu
    GET  /api/products?q=&category=&after=&limit= search or browse: the shop's own range first, then the
                                                  wider catalog one page at a time
    GET  /api/products?sku=CB-CLS-6               one product or package, with its packages and offers
    GET  /api/bundles?q=&limit=                   packages
    GET  /api/offers                              automatic offers running now and coming up
    POST /api/price   {lines, coupon, customer_id, payment}                                  live cart quote
    POST /api/orders  {lines, coupon, customer_id, payment, idempotency_key, expected_total_paise}
    GET  /api/orders?id=ORD-...
    GET  /api/scenarios                           test carts with hand-worked answers (shop/scenarios.py)
    GET  /api/selfcheck                           every package recomputed and checked (shop/packages.py)

Errors are {"error": {"code", "message", ...}} with a stable code the page can act on.
"""
import json
import threading
import time
import uuid
from collections import OrderedDict, deque
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlsplit

from shop import packages
from shop.catalog import Catalog
from shop.db import Database
from shop.money import rupees
from shop.orders import Orders, masked
from shop.pricing import CartError
from shop.scenarios import SCENARIOS
from shop.seed import CATEGORIES, keep_offers_running, seed

MAX_BODY = 16_000
WORKERS = 8           # requests one server process works on at once; the others wait their turn, in order
QUEUE_SECONDS = 5     # a request that waited this long is answered "busy, try again" (503) straight away
DRAIN_LIMIT = 1_000_000  # an oversized body up to this size is read and discarded before the 413
LIMITS = {"orders": 30, "default": 240}  # requests per minute per visitor
MAX_VISITORS = 10_000


class RateLimiter:
    """Sliding one-minute window per visitor and bucket, bounded in memory (oldest visitor forgotten)."""

    def __init__(self):
        self.seen = OrderedDict()

    def allow(self, ip, bucket):
        now, key = time.monotonic(), (ip, bucket)
        times = self.seen.setdefault(key, deque())
        self.seen.move_to_end(key)
        while len(self.seen) > MAX_VISITORS:
            self.seen.popitem(last=False)
        while times and now - times[0] > 60:
            times.popleft()
        if len(times) >= LIMITS.get(bucket, LIMITS["default"]):
            return False
        times.append(now)
        return True


class App:
    def __init__(self, db_path, seed_size=None, limit=True, server=False):
        """seed_size: fill an empty database with the demo shop and keep its offer dates current.
        server: a long-running server process, which keeps the WAL short in the background (shop/db.py)."""
        self.db = Database(db_path)
        if server:
            self.db.checkpoint_in_background()
        if seed_size:
            if not seed(self.db, seed_size):
                keep_offers_running(self.db)
        self.catalog = Catalog(self.db)
        self.orders = Orders(self.db, self.catalog)
        self.limiter = RateLimiter() if limit else None
        self._checked = (0, None)  # (expires_at, the last package check)
        # Which running copy answered (sent as X-Shop-Copy). On Vercel each copy has its own demo
        # database, so the test page uses this to explain results that need one shared database.
        self.copy = uuid.uuid4().hex[:8]

    def handle(self, method, url, body=b"", ip="local"):
        """(status, payload) for one request. Never raises: unexpected errors become a 500 without details."""
        route, query = split_url(url)
        bucket = "orders" if route == "orders" and method == "POST" else "default"
        if self.limiter and not self.limiter.allow(ip, bucket):
            return 429, error("rate_limited", "Too many requests. Please wait a moment.")
        try:
            data = parse_body(body) if method == "POST" else {}
            return self.route(method, route, query, data)
        except CartError as e:
            status = 409 if e.code in CONFLICTS else 422 if e.code.startswith("coupon") or e.code == "cod_limit" else 400
            return status, error(e.code, e.message, **e.details)
        except Exception:
            return 500, error("server_error", "Something went wrong. Please try again.")

    def route(self, method, route, query, data):
        if (method, route) == ("GET", "health"):
            return 200, {"ok": True}
        if (method, route) == ("GET", "categories"):
            return 200, {"items": [{"id": c, "name": CATEGORIES.get(c, c.replace("-", " ").capitalize()), "count": n}
                                   for c, n in sorted(self.catalog.categories(), key=lambda c: list(CATEGORIES).index(c[0])
                                                      if c[0] in CATEGORIES else 99)]}
        if (method, route) == ("GET", "products"):
            if query.get("sku"):
                return self.product(query["sku"].strip().upper())
            return 200, self.browse(query)
        if (method, route) == ("GET", "bundles"):
            return 200, {"items": [item_json(i) for i in self.catalog.bundles(int_or(query.get("limit"), 20), query.get("q", ""))]}
        if (method, route) == ("GET", "offers"):
            return 200, self.offers()
        if (method, route) == ("POST", "price"):
            q, suggestions = self.orders.price(data.get("lines"), data.get("coupon"), data.get("customer_id"),
                                               data.get("payment", "prepaid"))
            return 200, {**q.as_dict(), "suggestions": suggestions}
        if (method, route) == ("GET", "scenarios"):
            return 200, {"items": [{**s, "lines": [{"sku": k, "qty": n} for k, n in s["lines"]]} for s in SCENARIOS]}
        if (method, route) == ("GET", "selfcheck"):
            return 200, {"packages": self.package_check()}
        if (method, route) == ("POST", "orders"):
            order, replayed = self.orders.place(data.get("customer_id"), data.get("lines"), data.get("coupon"),
                                                data.get("payment", "prepaid"), data.get("idempotency_key", ""),
                                                data.get("expected_total_paise"))
            return (200 if replayed else 201), {"order": public(order), "replayed": replayed}
        if (method, route) == ("GET", "orders"):
            order = self.orders.get(query.get("id", ""))
            return (200, {"order": public(order)}) if order else (404, error("unknown_order", "No such order."))
        return 404, error("not_found", "No such endpoint.")

    def package_check(self):
        """Recomputing every package is the most expensive read in the API, so the answer is kept for
        30 seconds: asking for it repeatedly cannot tie up the server."""
        expires, result = self._checked
        if expires < time.monotonic():
            result = packages.check(self.db, self.orders.clock())
            self._checked = (time.monotonic() + 30, result)
        return result

    def browse(self, query):
        """Search or a category: the shop's own range first (on the first page), then the wider catalog."""
        text, category, after = query.get("q", "").strip(), query.get("category") or None, query.get("after", "")
        items = self.catalog.search(text, after, int_or(query.get("limit"), 20), category)
        page = {"items": [item_json(i) for i in items], "next": items[-1].sku if items else None}
        if not after:
            page["featured"] = [item_json(i) for i in self.catalog.featured(category, text)]
            if text:
                page["packages"] = [item_json(i) for i in self.catalog.bundles(6, text)]
        return page

    def product(self, sku):
        item = self.catalog.items([sku]).get(sku)
        if not item:
            return 404, error("unknown_sku", "No such product.")
        data = item_json(item)
        now = self.orders.clock()
        if item.kind == "bundle":
            parts = self.catalog.items([s for s, _ in item.components])
            data["components"] = [{"sku": s, "qty": q, "name": parts[s].name, "price": parts[s].price}
                                  for s, q in item.components if s in parts]
        else:
            data["packages"] = [item_json(p) for p in self.catalog.packages_containing(sku)]
            data["offers"] = [{"id": o.id, "label": o.label, "ends_at": o.ends_at} for o in self.catalog.offers()
                              if o.live(now) and (sku in o.skus or o.category == item.category)]
        return 200, data

    def offers(self):
        now, own = self.orders.clock(), self.catalog.featured()
        out = {"now": now, "live": [], "upcoming": []}
        for o in self.catalog.offers():
            if o.ends_at and o.ends_at < now:
                continue
            skus = [i for i in own if i.sku in o.skus or i.category == o.category]
            entry = {"id": o.id, "label": o.label, "kind": o.kind, "badge": badge(o), "starts_at": o.starts_at,
                     "ends_at": o.ends_at, "category": o.category or (skus[0].category if skus else None),
                     "skus": [i.sku for i in skus]}
            out["live" if o.live(now) else "upcoming"].append(entry)
        return out


CONFLICTS = {"out_of_stock", "price_changed", "coupon_used_up", "idempotency_key_reused"}
CATALOG_ROUTES = {"categories", "products", "bundles", "offers", "scenarios"}  # the same for every visitor


def split_url(url):
    """(route, query) from /api/products?q=x, or from Vercel's rewrite /api/index?route=products&q=x."""
    parts = urlsplit(url)
    query = {k: v[0] for k, v in parse_qs(parts.query).items()}
    return query.pop("route", None) or parts.path.removeprefix("/api/").strip("/"), query


def cache_control(method, url, status):
    """Catalog reads may be kept by a CDN for 30 s (on Vercel the CDN then answers instead of the
    function); the browser always asks again. Carts, orders and errors are never stored."""
    if method == "GET" and status == 200 and split_url(url)[0] in CATALOG_ROUTES:
        return "public, max-age=0, s-maxage=30, stale-while-revalidate=60"
    return "no-store"


def parse_body(body):
    if len(body) > MAX_BODY:
        raise CartError("too_large", "Request too large.")
    try:
        data = json.loads(body or b"{}")
    except (ValueError, RecursionError):  # RecursionError: thousands of nested brackets
        raise CartError("bad_json", "The request is not valid JSON.") from None
    if not isinstance(data, dict):
        raise CartError("bad_json", "The request must be a JSON object.")
    return data


def int_or(value, default):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def item_json(item):
    data = asdict(item)
    data["components"] = [{"sku": s, "qty": q} for s, q in item.components]
    data["in_stock"] = (item.stock or 0) > 0
    data["low_stock"] = 0 < (item.stock or 0) <= 10
    data.pop("stock")  # exact stock levels are not shown to the public
    return data


def public(order):
    """An order as the API shows it: the customer's email or phone is masked, so an order number that
    leaks (a shared screenshot) does not leak who placed it."""
    return {**order, "customer_id": masked(order["customer_id"])}


def client_ip(forwarded, direct, trust_proxy):
    """The visitor's address for the rate limit. X-Forwarded-For is only believed behind a proxy that
    sets it (Vercel overwrites it); otherwise anyone could send a new one with each request."""
    if trust_proxy and forwarded:
        return forwarded.split(",")[0].strip()
    return direct or "unknown"


def badge(offer):
    """A short label for a product card."""
    if offer.kind == "bxgy":
        return f"Buy {offer.buy} get {offer.get} free"
    if offer.kind == "mix":
        return f"Any {offer.size} for {rupees(offer.price)}"
    return f"{offer.basis_points / 100:g}% off"


def error(code, message, **details):
    return {"error": {"code": code, "message": message, **details}}


def make_handler(app, extra_headers=(), trust_proxy=False, workers=WORKERS, queue_seconds=QUEUE_SECONDS):
    """A BaseHTTPRequestHandler class for http.server (the local server and the load test).

    Every connection gets a thread, but only `workers` requests are worked on at once. Without that
    limit, the peak test's 400 connections meant 100 threads per process competing for Python's GIL:
    some requests waited over a minute, half-finished reads kept SQLite's WAL from restarting, and the
    servers had not recovered a minute after the overload ended. With it, extra requests queue in
    order, and one that has waited `queue_seconds` gets a quick 503 instead of a long silence (a retried
    checkout is safe: the same idempotency key returns the same order)."""
    gate = threading.BoundedSemaphore(workers)

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"  # keep-alive, so a busy client does not open a connection per request
        server_version, sys_version = "daily-brew-cart", ""

        def do_GET(self):
            self._serve("GET", b"")

        def do_POST(self):
            length = int(self.headers.get("content-length") or 0)
            if length > MAX_BODY:
                if length <= DRAIN_LIMIT:  # read it first, or the client sees a reset instead of the 413
                    self.rfile.read(length)
                self._send(413, error("too_large", "Request too large."), 0)
                self.close_connection = True
                return
            if (self.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
                self.rfile.read(length)
                return self._send(415, error("json_only", "Send JSON."), 0)
            self._serve("POST", self.rfile.read(length))

        def _serve(self, method, body):
            if not gate.acquire(timeout=queue_seconds):
                return self._send(503, error("busy", "The shop is very busy right now. Please try again in a moment."), 0)
            try:
                started = time.perf_counter()  # Server-Timing is the work itself, not the wait for a turn
                ip = client_ip(self.headers.get("x-forwarded-for"), self.client_address[0], trust_proxy)
                status, payload = app.handle(method, self.path, body, ip)
                seconds = time.perf_counter() - started
            finally:
                app.db.release()  # the connection goes back for the next request, whichever thread serves it
                gate.release()
            self._send(status, payload, seconds, cache_control(method, self.path, status))

        def _send(self, status, payload, seconds, cache="no-store"):
            data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            self.send_response(status)
            self.send_header("content-type", "application/json; charset=utf-8")
            self.send_header("content-length", str(len(data)))
            self.send_header("cache-control", cache)
            if status == 503:
                self.send_header("retry-after", "1")
            self.send_header("server-timing", f"app;dur={seconds * 1000:.1f}")
            self.send_header("x-shop-copy", app.copy)
            for key, value in extra_headers:
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(data)

        def handle(self):
            try:
                super().handle()
            except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
                pass  # the visitor closed a kept-open connection: normal, nothing to answer or log

        def log_message(self, *args):  # one line per request would slow a load test; errors still surface
            pass

    return Handler


def wsgi(app, trust_proxy=True):
    """The same API as a WSGI application: the standard way to run Python behind a web server, and what
    Vercel's Python runtime calls (a top-level `app` in api/index.py). Standard library only.
    trust_proxy: believe X-Forwarded-For, true on Vercel, which sets it to the real visitor's address."""

    def application(environ, start_response):
        started = time.perf_counter()
        method = environ.get("REQUEST_METHOD", "GET")
        url = environ.get("PATH_INFO", "/") + ("?" + environ["QUERY_STRING"] if environ.get("QUERY_STRING") else "")
        ip = client_ip(environ.get("HTTP_X_FORWARDED_FOR"), environ.get("REMOTE_ADDR"), trust_proxy)
        status, payload = 405, error("method_not_allowed", "Use GET or POST.")
        try:
            if method == "GET":
                status, payload = app.handle("GET", url, b"", ip)
            elif method == "POST":
                length = int_or(environ.get("CONTENT_LENGTH"), 0)
                kind = (environ.get("CONTENT_TYPE") or "").split(";")[0].strip().lower()
                if length > MAX_BODY:
                    status, payload = 413, error("too_large", "Request too large.")
                elif kind != "application/json":
                    status, payload = 415, error("json_only", "Send JSON.")
                else:
                    status, payload = app.handle("POST", url, environ["wsgi.input"].read(length) if length > 0 else b"", ip)
        finally:
            app.db.release()
        data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        start_response(f"{status} {REASONS.get(status, 'OK')}", [
            ("content-type", "application/json; charset=utf-8"), ("content-length", str(len(data))),
            ("cache-control", cache_control(method, url, status)),
            ("server-timing", f"app;dur={(time.perf_counter() - started) * 1000:.1f}"), ("x-shop-copy", app.copy)])
        return [data]

    return application


REASONS = {200: "OK", 201: "Created", 400: "Bad Request", 404: "Not Found", 405: "Method Not Allowed", 409: "Conflict",
           413: "Payload Too Large", 415: "Unsupported Media Type", 422: "Unprocessable Entity", 429: "Too Many Requests",
           500: "Internal Server Error"}
