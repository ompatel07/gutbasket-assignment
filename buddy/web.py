"""The demo API: validates input, limits visitors and spend, runs mine (and optionally the baseline).

The limits live in memory, so they are per server instance: good enough to stop casual abuse. The
hard stop is the spend limit set in the provider's own console.
"""
import os
import time
from collections import OrderedDict, deque
from urllib.parse import urlsplit

import baseline
import brew_buddy
import llm
from buddy import guard

MAX_CHARS = 300
MAX_PER_MINUTE = 12
COMPARE_WEIGHT = 3      # a comparison runs two models, so it uses up more of the allowance
MAX_VISITORS = 5000     # bounds memory: the oldest visitor is forgotten first
DAILY_BUDGET_INR = float(os.environ.get("DAILY_BUDGET_INR", "5"))

visitors = OrderedDict()  # ip -> times of recent requests
spend = {"day": None, "inr": 0.0}

os.chdir(llm.ROOT)  # baseline.load_kb() uses a relative path


def request_allowed(headers):
    """Only JSON, and only from our own page. Stops other sites from spending our quota through
    their visitors' browsers: a JSON content type forces a CORS preflight, which we never grant."""
    if (headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
        return False
    origin = headers.get("origin")
    return not origin or urlsplit(origin).netloc == headers.get("host")


def too_many(ip, weight=1):
    now = time.time()
    times = visitors.setdefault(ip, deque(maxlen=MAX_PER_MINUTE + COMPARE_WEIGHT))
    visitors.move_to_end(ip)
    while len(visitors) > MAX_VISITORS:
        visitors.popitem(last=False)
    while times and now - times[0] > 60:
        times.popleft()
    times.extend([now] * weight)
    return len(times) > MAX_PER_MINUTE


def spent_today():
    today = time.strftime("%Y-%m-%d")
    if spend["day"] != today:
        spend.update(day=today, inr=0.0)
    return spend["inr"]


def with_cost(result, tier):
    cost = llm.cost_inr(tier, result["input_tokens"], result["output_tokens"]) if tier else 0
    cost += llm.cost_inr("decider", result.get("decider_tokens", 0), 0)
    spent_today()
    spend["inr"] += cost
    return result | {"cost_inr": round(cost, 5), "model": llm.MODELS[tier]["id"] if tier else None}


def kb_entries(ids):
    """The KB entries an answer was based on, so a person can check its facts. "all" = the whole KB."""
    if ids == ["all"]:
        ids = list(brew_buddy.RETRIEVER.by_id)
    return [{k: brew_buddy.RETRIEVER.by_id[i][k] for k in ("id", "topic", "text")} for i in ids if i in brew_buddy.RETRIEVER.by_id]


def handle_ask(body, ip):
    """Returns (http_status, json_dict). Never leaks provider errors or keys."""
    question = body.get("question") if isinstance(body, dict) else None
    if not isinstance(question, str) or not question.strip() or len(question) > MAX_CHARS:
        return 400, {"error": f"Send a question of 1 to {MAX_CHARS} characters."}
    question, compare = question.strip(), body.get("compare") is True
    if too_many(ip, COMPARE_WEIGHT if compare else 1):
        return 429, {"error": "Too many questions in a minute. Please wait a little."}
    if spent_today() >= DAILY_BUDGET_INR and (compare or not brew_buddy.plan(question).text):
        return 503, {"error": "The demo has used its AI budget for today. Common questions still work."}
    try:
        history = body.get("history")  # earlier turns kept by the browser; buddy/memory.py cleans them
        try:
            mine = brew_buddy.answer(question, history=history)
        except llm.ProviderDown:  # one quick retry: ScaleMax sometimes answers 502 or times out
            time.sleep(1)
            mine = brew_buddy.answer(question, history=history)
        out = {"mine": with_cost(mine, mine["tier"]) | {"kb": kb_entries(mine["kb_ids"])}}
        if guard.redact(question) != question:
            out["sent_as"] = guard.redact(question)  # shows what providers saw, for checking by hand
        if compare:
            try:
                out["baseline"] = with_cost(baseline.answer(guard.redact(question)), "baseline")
            except Exception:  # the comparison is optional: never lose the real answer over it
                out["baseline"] = None
        return 200, out
    except llm.MissingKey:
        return 503, {"error": "The AI model is not connected yet. Common questions still work, they need no AI."}
    except llm.ProviderDown:
        return 503, {"error": "The AI provider is not answering right now. Please try again in a minute. Common questions still work."}
    except llm.RateLimited:
        return 429, {"error": "The AI quota is busy. Please try again in a minute."}
    except Exception:
        return 502, {"error": "The AI model did not answer. Please try again."}
