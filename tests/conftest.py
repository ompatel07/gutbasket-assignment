"""The tests must never spend money: no real keys, and no pause left over from another test."""
import pytest

import llm
from buddy import decide


@pytest.fixture(autouse=True)
def no_real_keys(monkeypatch):
    names = {p["key_env"] for p in llm.MODELS["providers"].values()} | {llm.MODELS["decider"]["key_env"]}
    for name in names:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(decide, "paused_until", 0.0)
