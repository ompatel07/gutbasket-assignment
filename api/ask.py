"""Vercel entry point: POST /api/ask {"question": "...", "compare": true}"""
import json
import sys
from http.server import BaseHTTPRequestHandler
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from buddy.web import handle_ask, request_allowed  # noqa: E402

MAX_BODY = 5000


class handler(BaseHTTPRequestHandler):
    server_version, sys_version = "brew-buddy", ""  # do not advertise the Python version

    def do_POST(self):
        if not request_allowed(self.headers):
            return self.reply(403, {"error": "Requests must be JSON and come from this site."})
        try:
            length = int(self.headers.get("content-length") or 0)
            if not 0 < length <= MAX_BODY:
                return self.reply(413, {"error": "Request too large."})
            body = json.loads(self.rfile.read(length))
        except ValueError:
            return self.reply(400, {"error": "Invalid JSON."})
        # Vercel overwrites x-forwarded-for with the real client IP, so it cannot be faked there.
        ip = (self.headers.get("x-forwarded-for") or self.client_address[0]).split(",")[0].strip()
        self.reply(*handle_ask(body, ip))

    def reply(self, status, payload):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("content-type", "application/json; charset=utf-8")
        self.send_header("content-length", str(len(data)))
        self.send_header("cache-control", "no-store")
        self.end_headers()
        self.wfile.write(data)
