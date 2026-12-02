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
    brew_buddy.answer("How do I make cold brew for a party of ten?", cache=fresh_cache())
    assert "1 part coarse-ground" in fake_llm[0]["system"]
    assert "BREW15" not in fake_llm[0]["system"]


def test_low_confidence_falls_back_to_whole_kb(fake_llm):
    brew_buddy.answer("is it organic", cache=fresh_cache())
    assert all(e["text"] in fake_llm[0]["system"] for e in load_entries())


def test_medical_always_carries_the_health_entry(fake_llm):
    brew_buddy.answer("I am pregnant, how much caffeine in one bottle?", cache=fresh_cache())
    assert "consult their doctor" in fake_llm[0]["system"] and "150 mg" in fake_llm[0]["system"]


def test_repeat_question_comes_from_cache(fake_llm):
    cache = fresh_cache()
    first = brew_buddy.answer("How do I make cold brew for a party of ten?", cache=cache)
    second = brew_buddy.answer("hi, how do I make cold brew for a party of ten??", cache=cache)
    assert len(fake_llm) == 1 and second["source"] == "cache" and second["answer"] == first["answer"]


@pytest.mark.parametrize("message", ["I have a heart condition, which roast is mildest?", "The bottle was leaking, refund please",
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


def test_cost_formula(monkeypatch):
    monkeypatch.setitem(llm.MODELS, "big", {"usd_per_million": {"input": 2, "cached_input": 1, "output": 4}})
    monkeypatch.setitem(llm.MODELS, "usd_inr", 100)
    assert llm.cost_inr("big", 1000, 100) == pytest.approx((1000 * 2 + 100 * 4) / 1e6 * 100)
    assert llm.cost_inr("big", 1000, 100, cached_tokens=1000) == pytest.approx((1000 * 1 + 100 * 4) / 1e6 * 100)


@pytest.mark.parametrize("name", ["models.json", "models.groq.json", "experiments/glm51-for-hard.json", "experiments/flash-think.json"])
def test_every_model_config_is_complete(name):
    models = json.loads((llm.ROOT / "config" / name).read_text(encoding="utf-8"))
    for role in ("baseline", "big", "small", "judge", "writer"):
        assert models[role]["provider"] in models["providers"] and models[role]["id"]
    for role in ("decider", "baseline", "big", "small", "judge", "writer"):
        price = models[role]["usd_per_million"]
        assert 0 <= price["cached_input"] <= price["input"] and price["output"] >= 0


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
    lines = (llm.ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    keys = [line for line in lines if "_API_KEY" in line and not line.startswith("#")]
    assert len(keys) == 3 and all(line.endswith("=") for line in keys)


def test_baseline_prompt_is_the_starter_prompt():
    assert baseline.SYSTEM_PROMPT.startswith("You are Brew Buddy, the friendly assistant for Daily Brew coffee.")
    assert json.dumps(baseline.load_kb()).count("kb-0") == len(load_entries())


def test_full_kb_has_the_baseline_facts_and_ignores_working_directory(monkeypatch, tmp_path):
    monkeypatch.chdir(llm.ROOT)
    assert all(e["text"] in brew_buddy.FULL_KB and e["text"] in baseline.load_kb() for e in load_entries())
    monkeypatch.chdir(tmp_path)
    assert baseline.load_kb() == ""          # the trap
    assert len(brew_buddy.FULL_KB) > 1000


def test_prompt_keeps_the_starter_rules_and_puts_the_kb_last():
    prompt = brew_buddy.CONCISE_PROMPT
    for line in baseline.SYSTEM_PROMPT.split("KNOWLEDGE BASE:")[0].strip().splitlines():
        assert line in prompt
    assert prompt.rstrip().endswith("{kb}")


def test_report_prices_each_answer_by_the_model_that_wrote_it():
    from eval import report
    row = {"tier": "big", "model": "glm-5.3-flash", "input_tokens": 1000, "output_tokens": 100, "cached_tokens": 0, "decider_tokens": 0}
    flash = report.PRICES["glm-5.3-flash"]
    assert report.row_cost(row, False) == pytest.approx((1000 * flash["input"] + 100 * flash["output"]) / 1e6 * llm.MODELS["usd_inr"])
    assert report.row_cost(dict(row, tier=None), False) == 0


class FakeResponse:
    def __init__(self, status, body=None):
        self.status_code, self.body, self.headers = status, body, {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise llm.requests.HTTPError(str(self.status_code))

    def json(self):
        if self.body is None:
            raise ValueError("not JSON")
        return self.body


@pytest.mark.parametrize("bad", [FakeResponse(520), FakeResponse(503), FakeResponse(200, None)])
def test_a_provider_hiccup_is_retried_and_not_timed(monkeypatch, bad):
    good = FakeResponse(200, {"usage": {"prompt_tokens": 10, "completion_tokens": 2},
                              "choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]})
    replies = [bad, good]
    monkeypatch.setenv(llm.MODELS["providers"][llm.MODELS["big"]["provider"]]["key_env"], "test")
    monkeypatch.setattr(llm.requests, "post", lambda *a, **k: replies.pop(0))
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    assert llm.with_retry(llm.chat, "system", "user", tier="baseline")[0] == "ok" and replies == []


@pytest.mark.parametrize("word, known, typo", [("leek", "leak", True), ("refnd", "refund", True), ("shipp", "ship", True),
                                               ("charg", "chang", False), ("back", "bank", False), ("band", "bank", False),
                                               ("thand", "than", False), ("stop", "stor", False), ("leak", "leak", False)])
def test_only_common_slips_count_as_typos(word, known, typo):
    from buddy.retrieval import is_typo
    assert is_typo(word, known) is typo


@pytest.mark.parametrize("question, needed", [("the bottle was leeking", "kb-019"),
                                              ("caffeine in cold brew compared to a normal cup", "kb-011")])
def test_search_survives_a_typo_and_a_synonym(question, needed):
    """Both were misses on the dev half of the blind set."""
    entries, confident = brew_buddy.RETRIEVER.search(question)
    assert confident and needed in [e["id"] for e in entries]


def test_hinglish_words_are_not_corrected_into_english_ones():
    assert brew_buddy.RETRIEVER.known("hota") == "hota"


def test_a_timeout_is_retried_and_counted(monkeypatch):
    good = FakeResponse(200, {"usage": {"prompt_tokens": 10, "completion_tokens": 2},
                              "choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]})
    calls = []

    def post(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise llm.requests.Timeout("slow")
        return good

    monkeypatch.setenv(llm.MODELS["providers"][llm.MODELS["big"]["provider"]]["key_env"], "test")
    monkeypatch.setattr(llm.requests, "post", post)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    before = llm.provider_errors
    assert llm.with_retry(llm.chat, "system", "user", tier="baseline")[0] == "ok" and llm.provider_errors == before + 1


def test_a_down_model_falls_back_and_the_answer_is_priced_by_who_answered(monkeypatch):
    used = []

    def call_model(system, user, tier):
        used.append(tier)
        if tier == "small":
            raise llm.ProviderDown(1)
        llm.last_call.update(tier=tier, model=llm.MODELS[tier]["id"])
        return "fallback answer", 100, 10

    monkeypatch.setattr(llm, "call_model", call_model)
    monkeypatch.setitem(llm.MODELS["small"], "fallback", "baseline")
    result = brew_buddy.answer("how strong is the dark one really", cache=AnswerCache("t"))
    assert used == ["small", "baseline"] and result["tier"] == "baseline" and result["answer"] == "fallback answer"


def test_the_judge_never_falls_back_to_the_models_it_judges():
    assert "fallback" not in llm.MODELS["judge"]


def test_a_table_is_marked_by_one_judge_only(monkeypatch):
    from eval import report
    rows = [{"question": f"q{i}", "answer": "a"} for i in range(3)]
    keys = [report.answer_key(r["question"], r["answer"]) for r in rows]
    verdicts = {"judge": {keys[0]: {"good": True}, keys[1]: {"good": True}},             # Qwen missed one answer
                "judge_backup": {k: {"good": False} for k in keys}}                      # the backup marked all
    monkeypatch.setattr(report, "load_verdicts", lambda role: verdicts[role])
    monkeypatch.setitem(llm.MODELS, "judge_backup", {"id": "backup-model"})
    store, judge_id = report.chosen_judge(rows)
    assert judge_id == "backup-model" and report.count_good(rows, store) == (0, 3)
    verdicts["judge"][keys[2]] = {"good": True}                                         # Qwen catches up: Qwen again
    assert report.chosen_judge(rows)[1] == llm.MODELS["judge"]["id"]


def test_measurements_never_fall_back_to_another_model(monkeypatch):
    def call_model(system, user, tier):
        raise llm.ProviderDown(1)

    monkeypatch.setattr(llm, "call_model", call_model)
    monkeypatch.setitem(llm.MODELS["small"], "fallback", "baseline")
    monkeypatch.setattr(llm, "allow_fallback", False)
    with pytest.raises(llm.ProviderDown):
        llm.chat("system", "user", tier="small")


def test_judge_asks_again_when_the_reply_is_empty(monkeypatch):
    from eval import judge
    replies = ["", '{"good": true, "why": "ok"}']
    monkeypatch.setattr(llm, "chat", lambda system, user, tier="big": (replies.pop(0), 100, 10))
    assert judge.judge("q", "expected", "answer", "kb")["good"] is True and replies == []


def test_fallback_chain_tries_the_cheapest_spare_first(monkeypatch):
    tried = []

    def call_model(system, user, tier):
        tried.append(tier)
        if tier != "baseline":
            raise llm.ProviderDown(1)
        llm.last_call.update(tier=tier, model="x")
        return "ok", 1, 1

    monkeypatch.setattr(llm, "call_model", call_model)
    monkeypatch.setattr(llm, "allow_fallback", True)
    monkeypatch.setitem(llm.MODELS["small"], "fallback", ["spare", "baseline"])
    assert llm.chat("s", "u", tier="small")[0] == "ok" and tried == ["small", "spare", "baseline"]


def test_spare_costs_about_the_same_as_the_cheap_model():
    small, spare = llm.MODELS["small"]["usd_per_million"], llm.MODELS["spare"]["usd_per_million"]
    assert spare["input"] <= 1.2 * small["input"] and spare["output"] <= 1.2 * small["output"]
