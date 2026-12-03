import sys
from pathlib import Path

import pytest

CART = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(CART))

from shop.http import App  # noqa: E402


@pytest.fixture
def app(tmp_path):
    """A small seeded shop in its own database file, with the rate limiter off."""
    return App(tmp_path / "shop.db", seed_size=300, limit=False)


@pytest.fixture
def conn(app):
    return app.db.conn()
