"""Local demo: python dev_server.py, then open http://localhost:8000"""
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from api.ask import handler
from llm import ROOT


class DevHandler(handler, SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        SimpleHTTPRequestHandler.__init__(self, *args, directory=str(ROOT / "public"), **kwargs)


if __name__ == "__main__":
    print("Brew Buddy demo: http://localhost:8000")
    ThreadingHTTPServer(("127.0.0.1", 8000), DevHandler).serve_forever()
