"""Local demo: python dev_server.py, then open http://localhost:8000

Serves public/ and /api/ask with the same security headers as Vercel (read from vercel.json), so a
content-security-policy mistake shows up here first.
"""
import json
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from api.ask import handler
from llm import ROOT

CONFIG = json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))
HEADERS = [(h["key"], h["value"]) for rule in CONFIG["headers"] for h in rule["headers"]]


class DevHandler(handler, SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        SimpleHTTPRequestHandler.__init__(self, *args, directory=str(ROOT / "public"), **kwargs)

    def end_headers(self):
        for key, value in HEADERS:
            self.send_header(key, value)
        super().end_headers()


if __name__ == "__main__":
    print("Brew Buddy demo: http://localhost:8000", flush=True)
    ThreadingHTTPServer(("127.0.0.1", 8000), DevHandler).serve_forever()
