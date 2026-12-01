"""Decides, without an LLM, how a message should be handled. First match wins:

1. medical        -> LLM, big model, health-safety entry pinned. Never skipped, never cached.
2. order status   -> fixed hand-over reply, no LLM call.
3. complaint or several questions in one message -> LLM, big model.
4. everything else -> LLM, small model.

Skipping the LLM is only safe when order status is the ONLY thing asked, so any sign of a
second intent (refund, cancel, leak, "how", ...) blocks the skip. A missed skip costs a
fraction of a paisa; a wrong skip ignores a customer.
"""
import re
from dataclasses import dataclass

MEDICAL = re.compile(
    r"pregnan|breast ?feed|\bheart\b|cardiac|\bbp\b|blood pressure|medicin|medicat|medical|\btablets?\b|"
    r"\bpills?\b|\bdawai?\b|diabet|doctor|anxiety|palpitation|insomnia|acidity|gastri|ulcer|thyroid|kidney|"
    r"\bliver\b|allerg|surgery|migraine|asthma|epilep|\bkids?\b|\bchild|\bbab(y|ies)\b|bacch|toddler|"
    r"year[- ]old|symptom|disease|chest pain|cholesterol|\bpcod|\bpcos|\bsafe for\b", re.I)

THING = r"(order|parcel|package|shipment|delivery|courier|coffee|cold brew|beans)"
NOT = r"(hasn'?t|has not|haven'?t|have not|not|never|didn'?t|did not|isn'?t)"
NAHI = r"(nahi|nahin|nhi|nai)"
ORDER_STATUS = [re.compile(p, re.I) for p in (
    rf"\bwhere('?s| is| are)? my {THING}",
    rf"\b(my|the) {THING}\b.{{0,25}}\b{NOT}\b.{{0,15}}\b(arriv|come|came|deliver|reach|receiv)",
    rf"\b{NOT}\b.{{0,12}}\b(received?|got|get)\b.{{0,15}}\b{THING}",
    rf"\b{THING}\b.{{0,15}}\bstatus\b|\bstatus of\b.{{0,15}}\b{THING}",
    rf"\btrack(ing)?\b.{{0,25}}\b(order|parcel|package|shipment|updat)",
    rf"\bwhen (will|is)\b.{{0,10}}\bmy {THING}\b",
    rf"\b{THING}\b.{{0,30}}\b{NAHI}\b.{{0,8}}\b(aaya|aya|aayi|ayi|mila|mili|pahun?cha|pohcha)",
    rf"\b(mera|meri|mere)\b.{{0,15}}\b{THING}\b.{{0,15}}\b(kahan?|kidhar|kab)\b",
    rf"\bkab\b.{{0,25}}\b(mera|meri|mere)\b.{{0,15}}\b{THING}",
)]
OTHER_INTENT = re.compile(
    r"\balso\b|\bhow\b|\bcancel|refund|\breturn|\bmoney\b|\bpais[ea]\b|\bwapas\b|\bchang|address|damag|\bleak|"
    r"broken|\bwrong\b|missing|\bwarm\b|expir|replac|coupon|\bcode\b|\bstore\b|\bstorage\b|caffeine|\bprice\b|"
    r"\bcharges?\b|subscri|kaise|\bgalat\b|kharab|toota|\btuta\b|badal", re.I)

ANGRY = re.compile(
    r"worst|pathetic|terrible|horrible|disgust|useless|fraud|scam|cheat|\bangry\b|fed up|ridiculous|"
    r"consumer (court|forum)|never (again|buying)|bakwas|ghatiya|!{2,}", re.I)
PROBLEM = re.compile(r"damag|\bleak|broken|\bwrong\b|missing|refund|money back|kharab|galat|toota", re.I)
ORDER_ID = re.compile(r"\bDB\d{4,6}\b", re.I)


@dataclass(frozen=True)
class Route:
    kind: str                # "order_status" or "llm"
    tier: str                # "small" or "big" (ignored for order_status)
    reason: str
    medical: bool = False
    personal: bool = False   # about this one customer, so the answer must not be cached


def classify(message):
    order_id = bool(ORDER_ID.search(message))
    angry = bool(ANGRY.search(message))
    if MEDICAL.search(message):
        return Route("llm", "big", "medical", medical=True, personal=True)
    if (any(p.search(message) for p in ORDER_STATUS)
            and not OTHER_INTENT.search(message) and len(message.split()) <= 25):
        return Route("order_status", "small", "order status only", personal=True)
    if angry or PROBLEM.search(message):
        return Route("llm", "big", "complaint", personal=True)
    if message.count("?") > 1 or re.search(r"\balso\b", message, re.I):
        return Route("llm", "big", "several questions", personal=order_id)
    return Route("llm", "small", "simple", personal=order_id)
