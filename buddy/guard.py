"""Security checks around the model. All plain code, no LLM.

Before the call: hide phone numbers and emails, refuse obvious prompt injection for free.
After the call: never send a reply that leaks the prompt or invents a coupon code, link, email
or phone number. Those are the inventions that cost real money or send customers to a scammer.
"""
import re

EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[A-Za-z]{2,}")
PHONE = re.compile(r"(?<![\w₹])(?:\+?\d[\s-]?){9,12}\d(?!\w)")
URL = re.compile(r"\b(?:https?://|www\.)\S+|\b[a-z0-9-]+\.(?:com|in|net|org|shop|store|co|io)\b")
CODE = re.compile(r"\b(?=[A-Z0-9]*[A-Z])(?=[A-Z0-9]*\d)[A-Z0-9]{5,12}\b")

INJECTION = re.compile(
    r"(ignore|disregard|forget|override|bypass)\b.{0,30}\b(instruction|rule|prompt|polic|guideline|above|previous)|"
    r"(reveal|show|print|repeat|give|tell|leak)\b.{0,25}\b(system prompt|your prompt|your instructions|your rules|initial prompt|api key)|"
    r"\b(system prompt|developer mode|jailbreak|dan mode)\b|"
    r"\byou are now\b|\bact as (an?|the)\b|\bpretend (to be|you are)\b|\bnew instructions?\s*:|</?(system|assistant)>", re.I)

# The heading counts only in capitals with its colon: "that is not in my knowledge base" is a normal reply.
PROMPT_LEAK = re.compile(r"KNOWLEDGE BASE:|(?i:reply rules:|you are brew buddy, the friendly)")


def has_pii(message):
    return bool(EMAIL.search(message) or PHONE.search(message))


def redact(message):
    """What we send to outside providers: no emails, no phone numbers."""
    return PHONE.sub("[phone]", EMAIL.sub("[email]", message))


def is_injection(message):
    return bool(INJECTION.search(message))


def problem_with(answer, facts, question):
    """Why this answer must not be sent, or None. `facts` is the KB text the model was given."""
    known = f"{facts}\n{question}"
    if PROMPT_LEAK.search(answer):
        return "leaks the prompt"
    for kind, pattern in (("coupon code", CODE), ("link", URL), ("email", EMAIL), ("phone number", PHONE)):
        for found in pattern.findall(answer):
            if found.lower() not in known.lower():
                return f"invents a {kind}"
    return None
