"""Vercel entry point. Every /api/* path is rewritten here (vercel.json) and routed by shop/http.py.

Vercel runs several short-lived copies of this function, each with its own /tmp. The demo seeds a
catalog into /tmp on a cold start, so stock and orders are per copy and reset on redeploy: fine for
showing the cart, not for a real shop. In production DATABASE points at one shared database
(Postgres), and the same transactions keep every copy consistent. See cart/README.md.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shop.http import App, make_handler  # noqa: E402

app = App(os.environ.get("CART_DB", "/tmp/daily-brew-cart.db"), seed_size=int(os.environ.get("CATALOG_SIZE", "20000")))
handler = make_handler(app)
