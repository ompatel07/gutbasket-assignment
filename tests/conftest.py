"""The tests must never spend money and never depend on each other: no real keys, no pause, no cached
answers and no visitor counts left over from another test."""
import pytest

import brew_buddy
import llm
from buddy import decide, web


@pytest.fixture(autouse=True)
def no_real_keys(monkeypatch):
    names = {p["key_env"] for p in llm.MODELS["providers"].values()} | {llm.MODELS["decider"]["key_env"]}
    for name in names:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(decide, "paused_until", 0.0)


@pytest.fixture(autouse=True)
def fresh_state():
    brew_buddy.CACHE._items.clear()
    web.visitors.clear()
    web.spend.update(day=None, inr=0.0)
