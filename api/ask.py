"""Vercel entry point: POST /api/ask {"question": "...", "compare": true}"""
import json
import sys
from http.server import BaseHTTPRequestHandler
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from buddy.web import handle_ask  # noqa: E402


class handler(BaseHTTPRequestHandler):
    def do_POST(self):
        try:
            length = min(int(self.headers.get("content-length") or 0), 5000)
            body = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            body = {}
        ip = (self.headers.get("x-forwarded-for") or self.client_address[0]).split(",")[0].strip()
        status, payload = handle_ask(body, ip)
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("content-type", "application/json; charset=utf-8")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
