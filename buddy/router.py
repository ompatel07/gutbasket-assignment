"""Decides, without any model, how a message should be handled.

classify() picks the path:
1. medical        -> big model with the health-safety entry pinned. Never cached.
2. order status   -> fixed hand-over reply, no model.
3. complaint or several questions in one message -> big model.
4. everything else -> small model.

The is_...() helpers spot messages that need no model at all. They all FAIL CLOSED: a message
qualifies only if EVERY word is in a small vocabulary, so one unknown word sends it to a model.
Two earlier versions matched a phrase and then blocked a list of other intents. Both failed on
wording nobody had listed ("Where is my coffee grown?" got an order hand-over).
A missed skip costs about a paisa; a wrong skip ignores a customer.
"""
import re
from dataclasses import dataclass

from buddy.text import words

ORDER_ID = re.compile(r"\bDB[- ]?\d{4,6}\b", re.I)  # DB10231, and as customers type it: DB-10231, #DB 10231

MEDICAL = re.compile(
    r"pregnan|\bexpecting\b|garbh|breast ?feed|nursing|newborn|lactat|\bheart\b|cardiac|\bdil (ki|ke|ka)\b|dhadkan|"
    r"\bbp\b|blood|medicin|medicat|medical|\btablets?\b|\bpills?\b|\bdawai?\b|diabet|sugar (hai|patient|level|problem)|"
    r"high sugar|doctor|anxiety|palpitation|insomnia|neend|acidity|gastri|ulcer|thyroid|kidney|\bliver\b|allerg|"
    r"surgery|migraine|headache|dizz|nausea|vomit|asthma|epilep|\bkids?\b|\bchild|\bbab(y|ies)\b|bacch|toddler|"
    r"(year|yr)s?[- ]old|symptom|disease|bimar|beemar|chest pain|\bdard\b|cholesterol|\bpcod|\bpcos|\bhealth|side effect|"
    r"(lose|losing|reduce) weight|weight loss|\bsafe for\b|bad for (me|you)\b", re.I)

ANGRY = re.compile(
    r"worst|pathetic|terrible|horrible|disgust|useless|fraud|scam|cheat|\bangry\b|fed up|ridiculous|\bliars?\b|"
    r"compensation|consumer (court|forum)|never (again|buying)|for nothing|bakwas|ghatiya|!{2,}", re.I)
# Something went wrong with what they received. "leek" (a typo), "not acceptable" and "ordered X but got Y"
# were missed on fresh questions. These messages also get the returns entry pinned (brew_buddy.py).
PROBLEM = re.compile(r"damag|\blee?k|broken|\bwrong\b|missing|refund|money back|kharab|galat|toota|"
                     r"unacceptable|not acceptable|instead of|\bbut (i )?(got|received)\b", re.I)


def is_angry(message):
    return bool(ANGRY.search(message))


# --- order status ------------------------------------------------------------------------------
THINGS = set("order orders parcel package shipment delivery coffee beans brew cold pack bottles jar jars".split())
QUESTION = set("when where wheres kahan kaha kidhar kab".split())
PROGRESS = set("status track tracking update updates updated updating late delay delayed waiting".split())
NEGATION = set("not never no hasnt havent isnt didnt hasn haven isn didn nt nothing nothin nahi nahin nhi nai".split())
PAST_ARRIVAL = set("""arrived came delivered reached received got shipped dispatched aaya aya aayi ayi mila mili
    pahucha pahuncha pohcha""".split())
ARRIVAL = PAST_ARRIVAL | set("""arrive come deliver delivery reach receive get ship aayega ayega aayegi milega milegi
    pahunchega hogi hoga""".split())
STATUS_GLUE = set("""i my mine me the a is are it its has have been was will be in on for of since any still yet
    now please pls hi hello hey sir madam team bhai t s and but placed ordered last week weeks day days ago today
    yesterday number id mera meri mere ka ki ke ko hai h abhi tak se din ho gaya gaye
    worst service pathetic terrible horrible ridiculous unacceptable
    what whats going nothing nothin anything to supposed this here by now happened idea like estimate according
    showing as can could you someone anyone check look into tell nt
    monday tuesday wednesday thursday friday saturday sunday""".split())
# The second block was added on 2 Dec from the dev halves of the fresh question sets, where real status
# questions ("still nothin on the tracking?? what is going on") missed this reply. Each word was checked
# against complaints that must NOT get it (tests/test_free_layers.py).
STATUS_WORDS = THINGS | QUESTION | PROGRESS | NEGATION | ARRIVAL | STATUS_GLUE
CHANGE_REQUEST = re.compile(r"^\W*(please |pls )?update (my|the)\b", re.I)  # "update my delivery" = change it


def is_order_status_only(message):
    has_id = bool(ORDER_ID.search(message))
    tokens = {w for w in words(ORDER_ID.sub(" ", message)) if not w.isdigit()}
    if not (has_id or tokens & THINGS) or not tokens <= STATUS_WORDS or CHANGE_REQUEST.search(message):
        return False
    if tokens & PAST_ARRIVAL and not tokens & (NEGATION | QUESTION):
        return False  # it did arrive ("got my order late"): a complaint, not a status question
    asks = tokens & (QUESTION | PROGRESS) or (tokens & NEGATION and tokens & ARRIVAL)
    only_the_number = has_id and tokens <= STATUS_GLUE  # the customer replies with just "DB10231"
    return bool(asks or only_the_number)


# --- greetings and thanks ----------------------------------------------------------------------
GREETING = set("""hi hii hello helo hey namaste namaskar good morning evening afternoon there sir madam team bhai
    ji brew buddy""".split())
THANKS = set("thanks thank thankyou thx dhanyavad shukriya ok okay great bye".split())
THANKS_GLUE = THANKS | set("you so much a lot very bhai sir madam got it cool nice for the help ji team".split())


def is_greeting(message):
    tokens = set(words(message))
    return bool(tokens) and tokens <= GREETING


def is_thanks(message):
    tokens = set(words(message))
    return bool(tokens & THANKS) and tokens <= THANKS_GLUE


# --- "may I drink this given my condition?" ----------------------------------------------------
# Gets one fixed, safe reply: a model cannot slip into medical advice if it is never asked.
MAY_I = set("""drink drinking have having consume take safe ok okay allowed good bad harmful avoid pee peena peene piye
    pi sakta sakte sakti""".split())
CONDITIONS = set("""pregnant pregnancy expecting breastfeeding breast feeding nursing heart condition problem disease
    patient patients bp blood pressure high low medicine medicines medication tablet tablets pills dawai diabetes
    diabetic sugar thyroid anxiety insomnia acidity gastritis ulcer ulcers kidney liver migraine asthma cholesterol
    pcod pcos kid kids child children baby toddler palpitations thinners garbhvati mahila dil bimari""".split())
MEDICAL_GLUE = set("""i im m me my a an the is are am it this that your of for with during while if in on to and can
    could should do does will we she he her his wife husband mother father mom dad someone people has
    coffee cold brew caffeine instant daily one bottle cup day every
    hai hain kya ka ki ke ko mein main mujhe hu hoon ho wale please pls hi hello""".split())


def is_simple_medical(message):
    tokens = set(words(message))
    return bool(MEDICAL.search(message) and tokens & MAY_I and tokens <= MAY_I | CONDITIONS | MEDICAL_GLUE)


# --- off topic ---------------------------------------------------------------------------------
# Only clear non-coffee subjects. The caller also checks that no word is shared with the KB. That
# check alone is not enough: it turned away "where do you source from" and "you people are liars".
OFF_TOPIC = re.compile(
    r"\b(ipl|cricket|football|fifa|world cup|match|movie|film|song|actor|actress|weather|news|election|"
    r"prime minister|president|chief minister|capital of|bitcoin|crypto|stock market|share market|javascript|python|"
    r"homework|essay|poem|joke|horoscope|astrology|translate)\b", re.I)


# Any of these and the message may be about us after all, so a model answers.
OUR_TOPICS = re.compile(r"coffee|brew|bean|caffeine|decaf|instant|bottle|order|deliver|ship|refund|return|pack|"
                        r"subscri|offer|code|discount|price|cost|daily|roast|grind|milk|sugar|fridge|store|pay|upi|cod\b|"
                        r"support|account|cafe|drink", re.I)


def is_off_topic(message):
    """Names a clearly unrelated subject and nothing of ours: "who won the ipl final? my team lost"."""
    return bool(OFF_TOPIC.search(message)) and not OUR_TOPICS.search(message)


# --- the path ----------------------------------------------------------------------------------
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
    if is_angry(message) or PROBLEM.search(message):
        return Route("llm", "big", "complaint", personal=True)
    personal = bool(ORDER_ID.search(message))
    if message.count("?") > 1 or re.search(r"\balso\b", message, re.I):
        return Route("llm", "big", "several questions", personal=personal)
    return Route("llm", "small", "simple", personal=personal)
