"""Vercel entry point. Every /api/* path is rewritten here (vercel.json) and routed by shop/http.py.

Vercel's Python runtime looks for a top-level `app` (a WSGI or ASGI application), so `app` must be
exactly that: the shop's API wrapped as WSGI by shop.http.wsgi. Nothing else in this file may be called
`app`, `application` or `handler`. (The first version kept the shop object in a variable called `app`;
Vercel tried to call it as a web application and every request failed.)

Vercel runs several short-lived copies of this function, each with its own /tmp. The demo seeds a
catalog into /tmp on a cold start, so stock and orders are per copy and reset on redeploy: fine for
showing the shop, not for a real one. In production the database is one shared Postgres, and the same
transactions keep every copy consistent. See cart/README.md.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shop.http import App, wsgi  # noqa: E402

shop = App(os.environ.get("CART_DB", "/tmp/daily-brew-cart.db"), seed_size=int(os.environ.get("CATALOG_SIZE", "20000")),
           server=True)
app = wsgi(shop)
