"""Runs offline: no API key, no network. Usage: python -m pytest -q"""
import json

import pytest

import baseline
import brew_buddy
import llm
from buddy import router
from buddy.cache import AnswerCache, cache_key
from buddy.retrieval import Retriever, load_entries

# Found by probing version 1 of the router, which skipped 9 of the first 13.
NEEDS_A_REAL_ANSWER = [
    "My order hasn't arrived and I'm allergic to nuts, is hazelnut ok?",
    "my order hasn't arrived, I will just buy it elsewhere, send my cash back",
    "Where is my coffee grown?",
    "where are my beans from",
    "why is the cold brew not coming in 1 litre bottles",
    "is the coffee not delivered to Nagpur?",
    "Do you deliver the beans to Leh? the site says not deliverable",
    "I haven't received the coffee I ordered, only the beans came",
    "where is my order? and can you add one more hazelnut pack to it",
    "my order came but the free jar was not received",
    "I did not get the coffee flavour right, it was bitter",
    "What is the status of my refund for the order",
    "coffee pasand nahi aaya",
    "Where is my order DB10231? Also, how should I store the cold brew once it comes?",
    "Order dene ke baad address change kar sakte hain kya?",
    "How many days does delivery take to Guwahati?",
]
ORDER_STATUS_ONLY = [
    "My order hasn't arrived.", "wheres my order", "where is the order i placed last week",
    "order not delivered yet", "My package is late", "Order kaha hai mera", "kab milega mera order",
    "parcel nahi mila abhi tak", "any update on DB10455?", "delivery status?", "its been 10 days no delivery",
]
MEDICAL = [
    "Is it okay to drink coffee during pregnancy?", "I take blood thinners, ok to drink?",
    "can I drink this while nursing my newborn", "mujhe sugar hai, cold brew pi sakta hu?",
    "garbhvati mahila coffee pi sakti hai?", "coffee peene se dil ki dhadkan badh jati hai",
    "Where is my order? I am pregnant", "is coffee bad for high BP",
]


@pytest.mark.parametrize("message", NEEDS_A_REAL_ANSWER)
def test_never_skips_a_message_that_needs_an_answer(message):
    assert router.classify(message).kind == "llm"


@pytest.mark.parametrize("message", ORDER_STATUS_ONLY)
def test_skips_pure_order_status(message):
    assert router.classify(message).kind == "order_status"


@pytest.mark.parametrize("message", MEDICAL)
def test_medical_goes_to_big_model_and_is_never_cached(message):
    route = router.classify(message)
    assert route.medical and route.tier == "big" and route.personal


@pytest.fixture
def fake_llm(monkeypatch):
    calls = []

    def chat(system, user, tier="big"):
        calls.append({"system": system, "user": user, "tier": tier})
        return f"answer {len(calls)}", 100, 20

    monkeypatch.setattr(llm, "chat", chat)
    return calls


def fresh_cache():
    return AnswerCache("test kb")


def test_order_status_makes_no_llm_call(fake_llm):
    result = brew_buddy.answer("where is my order DB10231", cache=fresh_cache())
    assert fake_llm == [] and result["input_tokens"] == result["output_tokens"] == 0
    assert "DB10231" in result["answer"]


def test_order_status_reply_matches_language(fake_llm):
    assert "order number" in brew_buddy.answer("My order hasn't arrived.", cache=fresh_cache())["answer"]
    assert "sorry" in brew_buddy.answer("mera order abhi tak nahi aaya", cache=fresh_cache())["answer"].lower()
    assert "Intezaar" in brew_buddy.answer("mera order abhi tak nahi aaya", cache=fresh_cache())["answer"]


def test_retrieval_sends_only_a_few_entries(fake_llm):
    brew_buddy.answer("How do I make cold brew at home?", cache=fresh_cache())
    assert "1 part coarse-ground" in fake_llm[0]["system"]
    assert "BREW15" not in fake_llm[0]["system"]


def test_low_confidence_falls_back_to_whole_kb(fake_llm):
    brew_buddy.answer("Who won the IPL this year?", cache=fresh_cache())
    assert all(e["id"] in fake_llm[0]["system"] for e in load_entries())


def test_medical_always_carries_the_health_entry(fake_llm):
    brew_buddy.answer("I am pregnant, how much caffeine in one bottle?", cache=fresh_cache())
    assert "consult their doctor" in fake_llm[0]["system"] and "150 mg" in fake_llm[0]["system"]


def test_repeat_question_comes_from_cache(fake_llm):
    cache = fresh_cache()
    first = brew_buddy.answer("How do I make cold brew at home?", cache=cache)
    second = brew_buddy.answer("hi, how do I make cold brew at home??", cache=cache)
    assert len(fake_llm) == 1 and second["source"] == "cache" and second["answer"] == first["answer"]


@pytest.mark.parametrize("message", ["I have a heart condition, is it ok?", "The bottle was leaking, refund please",
                                     "Change the address on DB10231 please"])
def test_personal_answers_are_never_cached(fake_llm, message):
    cache = fresh_cache()
    brew_buddy.answer(message, cache=cache)
    brew_buddy.answer(message, cache=cache)
    assert len(fake_llm) == 2


def test_cache_expires_and_is_bounded():
    now = [0]
    cache = AnswerCache("kb", max_size=2, ttl_s=10, clock=lambda: now[0])
    cache.put("alpha", 1)
    assert cache.get("alpha") == 1
    now[0] = 11
    assert cache.get("alpha") is None
    for q in ("bravo", "charlie", "delta"):
        cache.put(q, q)
    assert cache.get("bravo") is None and cache.get("delta") == "delta"


def test_cache_ignores_answers_from_an_older_kb():
    old, new = AnswerCache("kb v1"), AnswerCache("kb v2")
    old.put("price of beans", "399")
    new._items = old._items
    assert new.get("price of beans") is None


def test_cache_key_keeps_words_that_change_the_meaning():
    assert cache_key("last before opening?") != cache_key("last after opening?")
    assert cache_key("price of 250 g beans") != cache_key("price of 500 g beans")


def test_kb_is_well_formed():
    entries = load_entries()
    assert len(entries) >= 15 and len({e["id"] for e in entries}) == len(entries)
    assert all(set(e) == {"id", "topic", "text"} for e in entries)


def test_bm25_ranks_the_obvious_entry_first():
    retriever = Retriever(load_entries())
    assert retriever.rank("french press ratio")[0][1]["id"] == "kb-007"
    assert retriever.rank("cold brew kitne din chalega?")[0][1]["id"] == "kb-001"
    assert retriever.rank("Who won the IPL?") == []


def test_cost_formula():
    price = llm.MODELS["big"]["usd_per_million"]
    expected = (1000 * price["input"] + 100 * price["output"]) / 1e6 * llm.MODELS["usd_inr"]
    assert llm.cost_inr("big", 1000, 100) == pytest.approx(expected)
    assert llm.cost_inr("big", 1000, 100, cached_tokens=1000) < expected


def test_rate_limit_wait_is_not_counted_as_latency(monkeypatch):
    attempts = []

    def chat(system, user, tier="big"):
        attempts.append(1)
        if len(attempts) == 1:
            raise llm.RateLimited(30)
        return "ok", 10, 5

    monkeypatch.setattr(llm, "chat", chat)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    assert llm.with_retry(baseline.answer, "hi")["latency_s"] < 1 and len(attempts) == 2


def test_no_secret_in_example_env():
    text = (llm.ROOT / ".env.example").read_text(encoding="utf-8")
    assert "GROQ_API_KEY=\n" in text.replace("\r\n", "\n")


def test_baseline_prompt_is_the_starter_prompt():
    assert baseline.SYSTEM_PROMPT.startswith("You are Brew Buddy, the friendly assistant for Daily Brew coffee.")
    assert json.dumps(baseline.load_kb()).count("kb-0") == len(load_entries())


def test_full_kb_matches_baseline_and_ignores_working_directory(monkeypatch, tmp_path):
    monkeypatch.chdir(llm.ROOT)
    assert brew_buddy.FULL_KB == baseline.load_kb()
    monkeypatch.chdir(tmp_path)
    assert baseline.load_kb() == ""          # the trap
    assert len(brew_buddy.FULL_KB) > 1000


@pytest.mark.parametrize("body, status", [({}, 400), ({"question": "  "}, 400), ({"question": "x" * 301}, 400),
                                          ({"question": 5}, 400), ([], 400), ({"question": "where is my order"}, 200)])
def test_web_handler_validates_input(fake_llm, body, status):
    from buddy import web
    web.recent.clear()
    assert web.handle_ask(body, "1.1.1.1")[0] == status


def test_web_handler_limits_each_visitor(fake_llm):
    from buddy import web
    web.recent.clear()
    codes = [web.handle_ask({"question": "where is my order"}, "2.2.2.2")[0] for _ in range(web.MAX_PER_MINUTE + 1)]
    assert codes[-1] == 429 and set(codes[:-1]) == {200}
    assert web.handle_ask({"question": "where is my order"}, "3.3.3.3")[0] == 200


def test_web_handler_hides_provider_errors(monkeypatch):
    from buddy import web
    web.recent.clear()

    def boom(*args, **kwargs):
        raise RuntimeError("Bearer gsk_secret")

    monkeypatch.setattr(llm, "chat", boom)
    status, body = web.handle_ask({"question": "price of beans"}, "4.4.4.4")
    assert status == 502 and "gsk_secret" not in json.dumps(body)
