"""brew_buddy.py: the cheaper Brew Buddy, built on top of baseline.py.

Same contract as baseline.answer(): one question in, one result dict out. The cost levers can
be switched on one by one, which is how eval/run.py measures what each of them is worth.
"""
import time

import baseline
import llm
from buddy import router
from buddy.cache import AnswerCache
from buddy.retrieval import Retriever, load_entries
from buddy.text import looks_hinglish

ALL_LEVERS = frozenset({"retrieval", "concise", "routing", "skip", "cache"})
HEALTH_ENTRY = "kb-003"

# Same text as baseline.load_kb(), but independent of the folder the process was started in
# (baseline's relative path silently gives an EMPTY KB when run from elsewhere, e.g. on Vercel).
FULL_KB = "".join(p.read_text(encoding="utf-8") + "\n" for p in sorted((llm.ROOT / "kb").iterdir()))
RETRIEVER = Retriever(load_entries())
CACHE = AnswerCache(kb_text="".join(e["text"] for e in RETRIEVER.entries))

# Appended to the baseline prompt by the "concise" lever: shorter answers (output tokens cost
# about twice as much as input) plus rules for the cases the baseline prompt leaves open.
REPLY_RULES = """
REPLY RULES:
- At most 3 short sentences of plain text, no headings or tables.
- Reply in the customer's own language (English, Hindi or Hinglish).
- Answer every part of the message.
- Health questions: never say whether it is safe; tell them to consult their doctor.
- Upset customer: apologise first.
- You cannot see orders or issue refunds. Never state an order's status or promise money; ask for the order number and hand over to the support team.
"""

HANDOVER = {
    "en": "I'm connecting you to our support team so they can check {what} for you. {ask}",
    "hinglish": "Aapka message hamari support team ko bheja jaa raha hai, woh {what} check karenge. {ask}",
}


def order_status_reply(question):
    """Fixed reply, no LLM. Wording follows kb-004: ask for the order number, hand over."""
    lang = "hinglish" if looks_hinglish(question) else "en"
    order_id = router.ORDER_ID.search(question)
    sorry = "Sorry for the wait! " if lang == "en" else "Intezaar ke liye sorry! "
    if order_id:
        what, ask = f"order {order_id.group().upper()}", ""
    elif lang == "en":
        what, ask = "your order", "Please share your order number (it starts with DB) so they can find it quickly."
    else:
        what, ask = "aapka order", "Please apna order number (DB se shuru hota hai) share kar dijiye."
    return (sorry + HANDOVER[lang].format(what=what, ask=ask)).strip()


def answer(question, levers=ALL_LEVERS, cache=CACHE):
    start = time.time()
    route = router.classify(question)

    def result(text, tok_in=0, tok_out=0, **extra):
        return {"question": question, "answer": text,
                "input_tokens": tok_in, "output_tokens": tok_out,
                "latency_s": round(time.time() - start, 3), **extra}

    if "skip" in levers and route.kind == "order_status":
        return result(order_status_reply(question), source="fixed reply", tier=None,
                      reason=route.reason, kb_ids=[])

    cacheable = "cache" in levers and not route.personal
    if cacheable:
        hit = cache.get(question)
        if hit:
            return result(hit["answer"], source="cache", tier=None,
                          reason="seen before", kb_ids=hit["kb_ids"])

    kb_text, kb_ids = FULL_KB, ["all"]
    if "retrieval" in levers:
        entries, confident = RETRIEVER.search(question, pin=[HEALTH_ENTRY] if route.medical else [])
        if confident or route.medical:
            kb_text = "\n".join(f"- {e['text']}" for e in entries)
            kb_ids = [e["id"] for e in entries]

    system = baseline.SYSTEM_PROMPT.format(kb=kb_text)
    if "concise" in levers:
        system += REPLY_RULES
    tier = route.tier if "routing" in levers else "big"
    text, tok_in, tok_out = llm.chat(system, question, tier=tier)

    if cacheable and text:
        cache.put(question, {"answer": text, "kb_ids": kb_ids})
    return result(text, tok_in, tok_out, source="llm", tier=tier, reason=route.reason, kb_ids=kb_ids)


if __name__ == "__main__":
    import sys
    print(answer(" ".join(sys.argv[1:]) or "How do I make cold brew at home?"))
