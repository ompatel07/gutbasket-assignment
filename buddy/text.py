"""Turning a customer message into comparable words. No LLM, no dependencies."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_LEXICON = json.loads((ROOT / "config" / "lexicon.json").read_text(encoding="utf-8"))
STOPWORDS = set(_LEXICON["stopwords"])


def words(text):
    return re.findall(r"[a-z0-9]+", text.lower().replace("'", "").replace("’", ""))


def stem(word):
    """Very light stemmer: opened/opening -> open, bottles -> bottl, shipped -> ship."""
    for suffix in ("ing", "ies", "ed", "es", "s", "e", "y"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[: -len(suffix)]
            if suffix in ("ing", "ed") and word[-1] == word[-2]:
                word = word[:-1]
            break
    return word


# "din" -> {"day"}: lets an English KB be searched with Hinglish and with synonyms.
SYNONYMS = {}
for _word, _meanings in _LEXICON["synonyms"].items():
    SYNONYMS.setdefault(stem(_word), set()).update(
        stem(w) for meaning in _meanings for w in words(meaning))


def search_terms(text):
    """Stemmed words without stopwords. Used for both KB entries and questions."""
    return [stem(w) for w in words(text) if w not in STOPWORDS]


def with_synonyms(terms):
    """Terms plus their synonyms / Hinglish translations, without duplicates."""
    terms = list(terms)
    for term in list(terms):
        terms.extend(sorted(SYNONYMS.get(term, ())))
    return list(dict.fromkeys(terms))


def expanded_terms(question):
    return with_synonyms(search_terms(question))


_MARKERS = set(_LEXICON["hinglish_markers"])
_STRONG = set(_LEXICON["strong_hinglish_markers"])


def looks_hinglish(text):
    found = set(words(text)) & _MARKERS
    return len(found) >= 2 or bool(found & _STRONG)
