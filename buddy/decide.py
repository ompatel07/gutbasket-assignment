"""Jev (TypeSafe AI): a decision model. It cannot write text. It picks one of our approved answers
and says how sure it is, for a fraction of the price of a chat call.

Optional: without TYPESAFE_API_KEY, or if Jev is slow or down, decide() returns None and the
message simply goes to the chat model. API: https://docs.typesafe.ai/api/system-one
"""
import os

import requests

import llm

OTHER = "something_else"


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
    config = llm.MODELS["decider"]
    key = os.environ.get(config["key_env"])
    if not key:
        return None
    try:
        response = requests.post(config["url"], json=build_request(message, intents),
                                 headers={"Authorization": f"Bearer {key}"}, timeout=config["timeout_s"])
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
