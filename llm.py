"""The only file that talks to model providers (any OpenAI-compatible API, see config/models.json).

Both baseline.py and brew_buddy.py go through chat(), with the same temperature,
token cap and reasoning settings, so the comparison between them is fair.
"""
import json
import os
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
MAX_OUTPUT_TOKENS = 1024  # includes the model's hidden reasoning tokens

# ScaleMax replays an identical request in about 1 second: same text, and no prompt_tokens_details.
# The eval gives every run its own token cap (1025, 1026, ...), which forces a fresh answer without
# touching the prompt. Always 0 outside the eval.
extra_output_tokens = 0
REPLAY_SECONDS = 1.5  # measured: replays came back in 0.8-1.1 s, fresh answers in 3-7 s

# The live page may fall back to another model when one is down. Measurements may not: eval/run.py
# switches this off, so a run fails loudly instead of quietly measuring a different model.
allow_fallback = True

# Timeouts, 5xx and broken replies that with_retry() retried. The eval reports them: the retry starts
# the timer again, so a slow failed attempt does not show in the latency.
provider_errors = 0

# Details of the most recent call. The baseline's call_llm() may only return three
# values, so the eval runner reads cached_tokens / finish_reason from here.
last_call = {}


class MissingKey(Exception):
    pass


class RateLimited(Exception):
    def __init__(self, retry_after):
        super().__init__(f"rate limited, retry in {retry_after}s")
        self.retry_after = retry_after


class ProviderDown(RateLimited):
    """A 5xx or a reply that is not JSON. Seen from ScaleMax (520): worth a retry after a short wait."""


def load_env():
    """Read .env (if present) without overriding variables that are already set."""
    path = ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and not key.startswith("#"):
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


load_env()
MODELS = json.loads((ROOT / os.environ.get("MODELS_CONFIG", "config/models.json")).read_text(encoding="utf-8"))
for _stream in (sys.stdout, sys.stderr):  # Windows pipes default to cp1252, which crashes on the rupee sign
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8")


def chat(system, user, tier="big"):
    """Call the model configured as `tier`. Returns (text, input_tokens, output_tokens).

    If that model is down, the roles listed in its "fallback" answer instead, in order (cheapest first in
    config/models.json). Which one really answered is in last_call["tier"] and last_call["model"], so it
    is priced correctly."""
    chain = [tier] + (fallbacks(tier) if allow_fallback else [])
    for role in chain[:-1]:
        try:
            return call_model(system, user, role)
        except ProviderDown:
            continue
    return call_model(system, user, chain[-1])


def fallbacks(tier):
    roles = MODELS[tier].get("fallback", [])
    return [roles] if isinstance(roles, str) else list(roles)


def call_model(system, user, tier):
    model = MODELS[tier]
    provider = MODELS["providers"][model["provider"]]
    key = os.environ.get(provider["key_env"])
    if not key:
        raise MissingKey(f"{provider['key_env']} is missing. Copy .env.example to .env and add a key.")
    started = time.time()
    try:
        response = requests.post(
            provider["base_url"] + "/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={
                "model": model["id"],
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": user}],
                "temperature": 0,
                provider["max_tokens_field"]: model.get("max_output_tokens", MAX_OUTPUT_TOKENS) + extra_output_tokens,
                **model["params"],
            },
            timeout=model.get("timeout_s", 25),
        )
    except (requests.Timeout, requests.ConnectionError):
        raise ProviderDown(2) from None
    if response.status_code == 429:
        raise RateLimited(float(response.headers.get("retry-after", 20)))
    if response.status_code >= 500:
        raise ProviderDown(5)
    response.raise_for_status()
    try:
        body = response.json()
    except ValueError:
        raise ProviderDown(5) from None
    usage = body["usage"]
    last_call.clear()
    last_call.update(
        tier=tier,
        model=model["id"],
        input_tokens=usage["prompt_tokens"],
        output_tokens=usage["completion_tokens"],
        cached_tokens=(usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0) or 0,
        finish_reason=body["choices"][0].get("finish_reason"),
        # A ScaleMax replay has no prompt_tokens_details AND comes back in about a second. Some keys omit
        # the details on fresh answers too, so the missing field alone is not enough.
        replayed=(model["provider"] == "scalemax" and usage.get("prompt_tokens_details") is None
                  and time.time() - started < REPLAY_SECONDS),
    )
    text = (body["choices"][0]["message"].get("content") or "").strip()
    return text, usage["prompt_tokens"], usage["completion_tokens"]


def with_retry(fn, *args, max_wait=90, **kwargs):
    """Run fn, waiting out rate limits.

    The wait happens OUT HERE, not inside chat(): fn starts its own timer again on every
    attempt, so time spent waiting for free-tier quota never counts as model latency.
    """
    global provider_errors
    for _ in range(12):
        try:
            return fn(*args, **kwargs)
        except RateLimited as exc:
            if exc.retry_after > max_wait:
                raise  # daily quota, not a per-minute one: stop instead of sleeping for hours
            provider_errors += isinstance(exc, ProviderDown)  # reported, because a retry restarts the timer
            time.sleep(exc.retry_after + 1)
    raise RuntimeError("still rate limited after 12 attempts")


def cost_inr(tier, input_tokens, output_tokens, cached_tokens=0):
    """Rupee cost of one call: tokens x (USD per million tokens) / 1,000,000 x USD-INR."""
    price = MODELS[tier]["usd_per_million"]
    usd = ((input_tokens - cached_tokens) * price["input"]
           + cached_tokens * price["cached_input"]
           + output_tokens * price["output"]) / 1_000_000
    return usd * MODELS["usd_inr"]
