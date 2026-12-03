"""Local cart demo, the same code as on Vercel.

    python cart/dev_server.py                      # http://localhost:8001, 20,000 products
    python cart/dev_server.py --size 100000        # a catalog of 1 lakh SKUs
    python cart/dev_server.py --db data/x.db --port 8765 --no-limit --no-static   # used by loadtest.py
"""
import argparse
import json
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from shop.http import App, make_handler  # noqa: E402

HEADERS = [(h["key"], h["value"]) for rule in json.loads((HERE / "vercel.json").read_text(encoding="utf-8"))["headers"]
           for h in rule["headers"]]


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 512  # many clients connecting at once


def handler_for(app, static, trust_proxy=False):
    api = make_handler(app, HEADERS, trust_proxy)

    class Handler(api, SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            SimpleHTTPRequestHandler.__init__(self, *args, directory=str(HERE / "public"), **kwargs)

        def list_directory(self, path):  # no folder listings: only the files the page links to
            self.send_error(404, "Not found")
            return None

        def do_GET(self):
            if self.path.startswith("/api/"):
                return api.do_GET(self)
            if not static:
                return self._send(404, {"error": {"code": "not_found", "message": "No such page."}}, 0)
            return SimpleHTTPRequestHandler.do_GET(self)

        def end_headers(self):
            if not self.path.startswith("/api/"):
                for key, value in HEADERS:
                    self.send_header(key, value)
            super().end_headers()

    return Handler


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=str(HERE / "data" / "cart.db"))
    parser.add_argument("--size", type=int, default=20_000, help="catalog size if the database is empty")
    parser.add_argument("--port", type=int, default=8001)
    parser.add_argument("--no-limit", action="store_true", help="no rate limit (load tests come from one address)")
    parser.add_argument("--no-static", action="store_true")
    parser.add_argument("--trust-proxy", action="store_true", help="behind a proxy that sets X-Forwarded-For")
    args = parser.parse_args()
    Path(args.db).parent.mkdir(parents=True, exist_ok=True)
    app = App(args.db, seed_size=args.size, limit=not args.no_limit, server=True)
    print(f"Daily Brew cart: http://localhost:{args.port}", flush=True)
    Server(("127.0.0.1", args.port), handler_for(app, not args.no_static, args.trust_proxy)).serve_forever()


if __name__ == "__main__":
    main()
