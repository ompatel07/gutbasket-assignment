"""Jev (TypeSafe AI): a decision model. It cannot write text. It picks one of our approved answers
and says how sure it is, for a fraction of the price of a chat call.

Optional: without its key, or if Jev is slow or down, decide() returns None and the message simply
goes to the chat model. If the key is refused, Jev is left alone for 10 minutes, so that a missing
credit balance does not add seconds to every message.

API: https://docs.typesafe.ai/api/system-one, reached through Vercel's AI Gateway:
https://vercel.com/docs/ai-gateway/sdks-and-apis/typesafe
"""
import os
import time

import requests

import llm

OTHER = "something_else"
REFUSED = (401, 402, 403)
PAUSE_S = 600
paused_until = 0.0


def build_request(message, intents):
    # Jev's docs say it leans towards the first option, so the first option is the safe one.
    criteria = {OTHER: "Anything not fully covered by exactly one option below"}
    criteria.update({i["id"]: i["about"] for i in intents})
    return {
        "model": llm.MODELS["decider"]["id"],
        "state": message,
        "questions": {
            "intent": {"type": "choice", "instructions": "Which option fully answers this customer message?",
                       "criteria": criteria},
            "medical": {"type": "noul", "instructions": "Mentions a health condition, pregnancy, medicine, a child or a body symptom"},
            "several": {"type": "noul", "instructions": "Asks for more than one thing, or has extra details the option does not cover"},
            "upset": {"type": "noul", "instructions": "The customer is upset or reports a problem"},
        },
    }


def decide(message, intents):
    """{"intent": id or None, "medical": bool, "input_tokens": int}, or None if Jev is unavailable."""
    global paused_until
    config = llm.MODELS["decider"]
    key = os.environ.get(config["key_env"])
    if not key or time.time() < paused_until:
        return None
    try:
        response = requests.post(config["url"], json=build_request(message, intents),
                                 headers={"Authorization": f"Bearer {key}"}, timeout=config["timeout_s"])
        if response.status_code in REFUSED:
            paused_until = time.time() + PAUSE_S
        response.raise_for_status()
        body = response.json()
        answers = body["answers"]
        choice = answers["intent"]
        sure = choice["confidence"] >= config["min_confidence"]
        clean = all(answers[q]["noul"] <= config["max_doubt"] for q in ("medical", "several", "upset"))
        known = choice["choice"] in {i["id"] for i in intents}
        return {"intent": choice["choice"] if sure and clean and known else None,
                "medical": answers["medical"]["noul"] >= 0.5,
                "input_tokens": body.get("usage", {}).get("input_tokens", 0)}
    except (requests.RequestException, KeyError, TypeError, ValueError):
        return None
