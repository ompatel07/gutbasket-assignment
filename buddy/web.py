"""The demo API: validates input, limits each visitor, runs mine (and optionally the baseline)."""
import os
import time
from collections import defaultdict, deque

import baseline
import brew_buddy
import llm

MAX_CHARS = 300
MAX_PER_MINUTE = 12
recent = defaultdict(deque)  # ip -> times of recent requests (per server instance, best effort)

os.chdir(llm.ROOT)  # baseline.load_kb() uses a relative path


def too_many(ip):
    now, times = time.time(), recent[ip]
    while times and now - times[0] > 60:
        times.popleft()
    times.append(now)
    return len(times) > MAX_PER_MINUTE


def with_cost(result, tier):
    cost = llm.cost_inr(tier, result["input_tokens"], result["output_tokens"]) if tier else 0
    return result | {"cost_inr": round(cost, 5), "model": llm.MODELS[tier]["id"] if tier else None}


def handle_ask(body, ip):
    """Returns (http_status, json_dict). Never leaks provider errors or keys."""
    question = body.get("question") if isinstance(body, dict) else None
    if not isinstance(question, str) or not question.strip() or len(question) > MAX_CHARS:
        return 400, {"error": f"Send a question of 1 to {MAX_CHARS} characters."}
    if too_many(ip):
        return 429, {"error": "Too many questions in a minute. Please wait a little."}
    try:
        mine = brew_buddy.answer(question.strip())
        out = {"mine": with_cost(mine, mine["tier"])}
        if body.get("compare"):
            try:
                out["baseline"] = with_cost(baseline.answer(question.strip()), "big")
            except Exception:  # the comparison is optional: never lose the real answer over it
                out["baseline"] = None
        return 200, out
    except llm.MissingKey:
        return 503, {"error": "The AI model is not connected yet. Order-status questions still work, they need no AI."}
    except llm.RateLimited:
        return 429, {"error": "The free AI quota is busy. Please try again in a minute."}
    except Exception:
        return 502, {"error": "The AI model did not answer. Please try again."}
