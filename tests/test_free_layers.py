"""Messages that must, or must never, be answered without a model. Offline."""
import pytest
import yaml

import brew_buddy
import llm
from buddy import decide
from buddy.approved import CONFIG, ApprovedAnswers, kb_hashes
from buddy.cache import AnswerCache
from buddy.retrieval import load_entries

CASES = yaml.safe_load((llm.ROOT / "eval" / "approved_cases.yaml").read_text(encoding="utf-8"))

# Found by probing: the first medical rule wrongly gave 10 of the first 14 a canned reply.
MEDICAL_PLUS_MORE = [
    "I am diabetic, do you sell a sugar free pack", "pregnant hu, kya aap gift wrap karte ho",
    "my child drank a whole bottle of cold brew what do I do", "I had chest pain since morning when I had your coffee",
    "My doctor said coffee is ok, which one is least strong",
    "my father is a heart patient, I want to gift him coffee, which one is good",
    "I have diabetes and the bottle I have tastes sweet, is that okay",
    "doctor asked me to take less caffeine, which of your coffee is good",
    "I take BP tablets, will you take back my unopened pack",
    "Can I drink coffee on fasting blood test day and when do you dispatch",
    "I'm pregnant and you sent a bad bottle, I drink it and have pain",
    "my baby shower is next week, do you have party packs", "is it safe for my health data on your site",
    "blood orange cold brew is good, do you have it", "I am pregnant, how much caffeine in one bottle?",
]
# Wrongly answered by an earlier version of a free layer, or close look-alikes.
MUST_REACH_A_MODEL = [
    "is it organic", "how soon will I receive things", "where do you source from", "what's inside", "any festive sale",
    "my name is spelled incorrectly", "I can't log in", "app crash", "I want compensation", "you people are liars",
    "thanks for nothing", "ok but when", "where is the coffee from", "got my order late", "update my delivery",
    "DB10231 cancel", "DB10231 came broken", "not my order", "great, now cancel it", "hi where is my refund",
    "my order came", "order DB10231 delivered but empty box",
]
PLAIN_MEDICAL = ["can i drink cold brew while breastfeeding", "is coffee safe for heart patients?",
                 "thyroid hai, coffee pi sakte hain?", "Can kids drink cold brew?"]


@pytest.mark.parametrize("message", MEDICAL_PLUS_MORE + MUST_REACH_A_MODEL + CASES["must_reach_chat"])
def test_not_answered_with_a_fixed_reply(message):
    assert brew_buddy.plan(message).text is None


@pytest.mark.parametrize("message, intent", CASES["match"])
def test_approved_answer(message, intent):
    assert brew_buddy.plan(message).intent == intent


@pytest.mark.parametrize("message", PLAIN_MEDICAL)
def test_plain_medical_reply_sends_to_doctor_and_never_judges(message):
    text = brew_buddy.plan(message).text.lower()
    assert "doctor" in text
    assert not any(word in text for word in (" is safe", "not safe", "avoid", "you can drink", "fine to"))


@pytest.mark.parametrize("message, reason", [("hi", "greeting"), ("thank you so much", "thanks"),
                                             ("Who won the IPL this year?", "off topic"), ("DB10231", "order status only")])
def test_other_free_replies(message, reason):
    assert brew_buddy.plan(message).reason == reason


def test_hinglish_question_gets_hinglish_approved_answer():
    assert "din" in brew_buddy.plan("cold brew kitne din chalega?").text
    assert "days" in brew_buddy.plan("How long does the cold brew last after opening?").text


def test_approved_answer_switches_off_when_its_kb_entry_changes():
    entries = load_entries()
    lock = kb_hashes(entries)
    changed = [dict(e, text=e["text"].replace("8 parts", "6 parts")) if e["id"] == "kb-002" else e for e in entries]
    answers = ApprovedAnswers(changed, lock=lock)
    assert answers.match("how to make cold brew") is None
    assert answers.match("hazelnut cold brew price") is not None
    assert not answers.is_fresh(["kb-002"]) and answers.is_fresh(["kb-005"])


def test_committed_answers_are_all_active():
    assert brew_buddy.APPROVED.disabled == []


def test_every_number_in_an_approved_answer_comes_from_its_kb_entries():
    import re
    by_id = {e["id"]: e["text"] for e in load_entries()}
    for intent in brew_buddy.APPROVED.intents:
        source = " ".join(by_id[k] for k in intent["kb"])
        for language in ("en", "hinglish"):
            missing = set(re.findall(r"\d+", intent[language])) - set(re.findall(r"\d+", source))
            assert not missing, (intent["id"], language, missing)


def test_unquoted_yaml_boolean_is_refused():
    config = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    config["intents"][0]["also"].append(True)  # what a bare `on` becomes
    with pytest.raises(ValueError):
        ApprovedAnswers(load_entries(), config=config, lock={})


# --- Jev -------------------------------------------------------------------------------------
class FakeJev:
    def __init__(self, intent, confidence=0.99, medical=0.0, several=0.0, upset=0.0, status=200):
        self.status_code, self.body = status, {
            "answers": {"intent": {"type": "choice", "choice": intent, "confidence": confidence},
                        "medical": {"noul": medical}, "several": {"noul": several}, "upset": {"noul": upset}},
            "usage": {"input_tokens": 480, "output_tokens": 60}}

    def raise_for_status(self):
        if self.status_code != 200:
            raise decide.requests.HTTPError(str(self.status_code))

    def json(self):
        return self.body


@pytest.fixture
def chat_calls(monkeypatch):
    calls = []

    def chat(system, user, tier="big"):
        calls.append({"system": system, "tier": tier})
        return "chat answer", 300, 60

    monkeypatch.setattr(llm, "chat", chat)
    return calls


def use_jev(monkeypatch, response):
    monkeypatch.setenv(llm.MODELS["decider"]["key_env"], "test")
    sent = []

    def post(url, **kwargs):
        sent.append(kwargs["json"])
        if isinstance(response, Exception):
            raise response
        return response

    monkeypatch.setattr(decide.requests, "post", post)
    return sent


QUESTION = "what is the right way to prep a batch of the cold stuff in my kitchen"


def ask(question=QUESTION):
    return brew_buddy.answer(question, cache=AnswerCache("test"))


def test_jev_sure_answer_replaces_the_chat_call(monkeypatch, chat_calls):
    use_jev(monkeypatch, FakeJev("make-cold-brew"))
    result = ask()
    assert chat_calls == [] and "1 part coarse-ground" in result["answer"] and result["decider_tokens"] == 480


@pytest.mark.parametrize("response", [
    FakeJev("make-cold-brew", confidence=0.6), FakeJev("make-cold-brew", several=0.8), FakeJev("make-cold-brew", upset=0.8),
    FakeJev(decide.OTHER), FakeJev("not-a-real-intent"), FakeJev("make-cold-brew", status=429),
    decide.requests.Timeout("slow"),
])
def test_jev_unsure_or_down_falls_back_to_chat(monkeypatch, chat_calls, response):
    use_jev(monkeypatch, response)
    assert ask()["answer"] == "chat answer" and len(chat_calls) == 1


def test_jev_can_catch_a_medical_message_our_words_missed(monkeypatch, chat_calls):
    use_jev(monkeypatch, FakeJev("make-cold-brew", medical=0.95))
    ask("my chakra aches when I have the cold stuff")
    assert chat_calls[0]["tier"] == "big" and "consult their doctor" in chat_calls[0]["system"]


def test_jev_is_not_paid_for_when_a_free_layer_answers(monkeypatch, chat_calls):
    sent = use_jev(monkeypatch, FakeJev("make-cold-brew"))
    ask("How do I make cold brew at home?")
    ask("my bottle is leaking, refund please")  # complaint: an approved answer would not fit anyway
    assert sent == []


@pytest.mark.parametrize("status, calls", [(401, 1), (402, 1), (403, 1), (429, 2), (500, 2)])
def test_jev_is_left_alone_after_a_refusal_but_not_after_a_hiccup(monkeypatch, chat_calls, status, calls):
    sent = use_jev(monkeypatch, FakeJev("make-cold-brew", status=status))
    ask()
    ask()
    assert len(sent) == calls and len(chat_calls) == 2


def test_jev_first_option_is_the_safe_one(monkeypatch, chat_calls):
    sent = use_jev(monkeypatch, FakeJev(decide.OTHER))
    ask()
    assert list(sent[0]["questions"]["intent"]["criteria"])[0] == decide.OTHER


# --- found on the fresh questions --------------------------------------------------------------
@pytest.mark.parametrize("message", ["where is my order? its been 5 days", "DB10231 kab aayega?"])
def test_order_status_reply_gives_the_kb_delivery_times_and_invents_nothing(message):
    import re
    text = brew_buddy.plan(message).text
    kb004 = {e["id"]: e["text"] for e in load_entries()}["kb-004"]
    assert "3–7" in text and set(re.findall(r"\d+", ORDER_ID_FREE(text))) <= set(re.findall(r"\d+", kb004))
    assert "starts with" not in text and "shuru" not in text


def ORDER_ID_FREE(text):
    return brew_buddy.router.ORDER_ID.sub("", text)


def test_order_status_reply_drops_the_times_when_kb_004_changes(monkeypatch):
    entries = [dict(e, text=e["text"].replace("3–7", "2–5")) if e["id"] == "kb-004" else e for e in load_entries()]
    monkeypatch.setattr(brew_buddy, "APPROVED", ApprovedAnswers(entries, lock=kb_hashes(load_entries())))
    text = brew_buddy.order_status_reply("where is my order")
    assert "3–7" not in text and "support team" in text


@pytest.mark.parametrize("message", ["the 2nd bottle was leeking, order DB4521", "i ordered classic but got hazelnut, not acceptable",
                                     "I got the dark roast instead of medium"])
def test_something_wrong_with_the_delivery_gets_the_returns_policy(message):
    p = brew_buddy.plan(message)
    assert p.reason == "complaint" and "kb-019" in p.kb_ids and not p.cacheable


def test_sealed_finds_the_unopened_shelf_life():
    assert "kb-009" in brew_buddy.plan("my beans are still sealed, can i keep them in the pantry?").kb_ids


# Added with the wider order-status and off-topic vocabulary (2 Dec): real wordings that must now be free...
NEWLY_FREE = [
    ("hey my order db9821 still nothin on the tracking?? what is going on", "order status only"),
    ("its been like a week since i ordered the beans and i still havent got it. any idea when it will come", "order status only"),
    ("order DB-44821 was supposed to arrive 5 days ago and still nothing, where is it", "order status only"),
    ("Hi, my order DB10482 was supposed to arrive by now but I haven't received it yet. Could you please look into this?", "order status only"),
    ("WHERE IS MY ORDER??? I ORDERED 5 DAYS AGO AND I HAVEN'T RECEIVED ANYTHING. THIS IS UNACCEPTABLE", "order status only"),
    ("who won the ipl final? my team lost and i need to talk about it", "off topic"),
]
# ...and look-alikes that must still reach a model, because they are complaints, requests or real questions.
STILL_A_MODEL = [
    "my order came wrong", "this is not my order", "my order is not what i ordered", "what is in the cold brew pack",
    "can you check if my order can be cancelled", "what happened to my order, the bottle is broken",
    "my beans are nothing like the picture", "where is the cold brew from", "where can i buy the cold brew pack",
    "when will the cold brew pack be back in stock", "is the cold brew pack still available", "what is going on with my refund",
    "where is my order?? its already friday, this is the third time i'm asking and i want my money back",
    "any news on my order", "is the weather too hot to ship cold brew", "translate this to hindi: how do i make cold brew",
    "my order still nothing", "i got nothing, the box was empty",
]


@pytest.mark.parametrize("message, reason", NEWLY_FREE)
def test_wider_vocabulary_answers_real_status_and_off_topic_messages(message, reason):
    assert brew_buddy.plan(message).reason == reason


@pytest.mark.parametrize("message", STILL_A_MODEL)
def test_wider_vocabulary_still_sends_look_alikes_to_a_model(message):
    assert brew_buddy.plan(message).text is None, brew_buddy.plan(message).reason


@pytest.mark.parametrize("message", ["my 8 yr old keeps asking for a cup of ur instant coffee, is it ok",
                                     "can my 10 yrs old son have cold brew", "my 5-year-old wants a sip"])
def test_child_ages_written_any_way_count_as_medical(message):
    """"8 yr old" was missed on the dev half of fresh set 2: no health entry was sent."""
    assert brew_buddy.router.classify(message).medical
