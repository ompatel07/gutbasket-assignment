"""Decides, without an LLM, how a message should be handled. First match wins:

1. medical        -> LLM, big model, health-safety entry pinned. Never skipped, never cached.
2. order status   -> fixed hand-over reply, no LLM call.
3. complaint or several questions in one message -> LLM, big model.
4. everything else -> LLM, small model.

Skipping the LLM is only right when order status is the ONLY thing asked. Version 1 matched
status phrases and then blocked a list of other intents; it failed open ("Where is my coffee
grown?" was skipped). This version fails closed: the skip happens only if EVERY word of the
message is in the small STATUS_WORDS vocabulary, so any unknown word sends it to the LLM.
A missed skip costs about a paisa; a wrong skip ignores a customer.
"""
import re
from dataclasses import dataclass

from buddy.text import words

MEDICAL = re.compile(
    r"pregnan|\bexpecting\b|garbh|breast ?feed|nursing|newborn|lactat|\bheart\b|cardiac|\bdil (ki|ke|ka)\b|dhadkan|"
    r"\bbp\b|blood|medicin|medicat|medical|\btablets?\b|\bpills?\b|\bdawai?\b|diabet|sugar (hai|patient|level|problem)|"
    r"high sugar|doctor|anxiety|palpitation|insomnia|neend|acidity|gastri|ulcer|thyroid|kidney|\bliver\b|allerg|"
    r"surgery|migraine|headache|dizz|nausea|vomit|asthma|epilep|\bkids?\b|\bchild|\bbab(y|ies)\b|bacch|toddler|"
    r"year[- ]old|symptom|disease|bimar|beemar|chest pain|\bdard\b|cholesterol|\bpcod|\bpcos|\bhealth|side effect|"
    r"(lose|losing|reduce) weight|weight loss|\bsafe for\b|bad for (me|you)\b", re.I)

# --- order status: a small closed vocabulary -------------------------------------------------
THINGS = set("order orders parcel package shipment delivery coffee".split())
ASKING = set("""where wheres when status track tracking update updates updated updating late delay delayed
    waiting kahan kaha kidhar kab""".split())
NEGATION = set("not never no hasnt havent isnt didnt hasn haven isn didn nahi nahin nhi nai".split())
ARRIVAL = set("""arrive arrived come came deliver delivered delivery reach reached receive received get got
    ship shipped dispatched aaya aya aayi ayi aayega ayega aayegi mila mili milega milegi pahucha pahuncha pohcha
    pahunchega hogi hoga""".split())
GLUE = set("""i my mine me the a is are it its has have been was will be in on for of since from any still yet
    now please pls hi hello hey sir madam team bhai t s and but placed ordered last week weeks day days ago today
    yesterday number id mera meri mere ka ki ke ko hai h abhi tak se din ho gaya gaye
    worst service pathetic terrible horrible ridiculous""".split())
STATUS_WORDS = THINGS | ASKING | NEGATION | ARRIVAL | GLUE
ORDER_ID = re.compile(r"\bDB\d{4,6}\b", re.I)


def is_order_status_only(message):
    has_id = bool(ORDER_ID.search(message))
    tokens = {w for w in words(ORDER_ID.sub(" ", message)) if not w.isdigit()}
    about_order = has_id or tokens & THINGS
    asks_status = tokens & ASKING or (tokens & NEGATION and tokens & ARRIVAL)
    return bool(about_order and asks_status and tokens <= STATUS_WORDS)


ANGRY = re.compile(
    r"worst|pathetic|terrible|horrible|disgust|useless|fraud|scam|cheat|\bangry\b|fed up|ridiculous|"
    r"consumer (court|forum)|never (again|buying)|bakwas|ghatiya|!{2,}", re.I)
PROBLEM = re.compile(r"damag|\bleak|broken|\bwrong\b|missing|refund|money back|kharab|galat|toota", re.I)


@dataclass(frozen=True)
class Route:
    kind: str                # "order_status" or "llm"
    tier: str                # "small" or "big" (ignored for order_status)
    reason: str
    medical: bool = False
    personal: bool = False   # about this one customer, so the answer must not be cached


def classify(message):
    if MEDICAL.search(message):
        return Route("llm", "big", "medical", medical=True, personal=True)
    if is_order_status_only(message):
        return Route("order_status", "small", "order status only", personal=True)
    if ANGRY.search(message) or PROBLEM.search(message):
        return Route("llm", "big", "complaint", personal=True)
    personal = bool(ORDER_ID.search(message))
    if message.count("?") > 1 or re.search(r"\balso\b", message, re.I):
        return Route("llm", "big", "several questions", personal=personal)
    return Route("llm", "small", "simple", personal=personal)
