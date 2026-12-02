"""BM25 keyword search over the knowledge base, written from scratch.

BM25 scores an entry higher when it contains the question's RARE words (idf), with
diminishing returns for repeats (K1) and a penalty for long entries (B).
"""
import glob
import math
import re
from collections import Counter

import yaml

from buddy.text import ROOT, search_terms, with_synonyms

K1, B = 1.5, 0.75
TOP_K = 3           # 3 entries on the dev halves missed one more needed entry than 4 (52 vs 53 of 54); each entry is ~45 tokens on every call
KEEP_RATIO = 0.25   # drop entries scoring below 25% of the best match
MIN_SCORE = 2.0     # below this we do not trust the search at all


VOWELS = set("aeiou")


def is_typo(word, known):
    """True if `word` is `known` with one common slip: a wrong vowel ("leek" for "leak"), a missing
    or extra vowel ("refnd"), or a letter typed twice. Any other one-letter change is a different
    word too often ("charge" and "change"), so it is not treated as a typo."""
    if len(word) == len(known):
        diff = [(a, b) for a, b in zip(word, known) if a != b]
        return len(diff) == 1 and diff[0][0] in VOWELS and diff[0][1] in VOWELS
    short, long = sorted((word, known), key=len)
    if len(long) - len(short) != 1:
        return False
    return any(long[:i] + long[i + 1:] == short and (letter in VOWELS or long[i - 1:i] == letter)
               for i, letter in enumerate(long))


def load_entries():
    entries = []
    for path in sorted(glob.glob(str(ROOT / "kb" / "*"))):
        with open(path, encoding="utf-8") as f:
            entries.extend(yaml.safe_load(f))
    return entries


class Retriever:
    def __init__(self, entries):
        self.entries = entries
        self.by_id = {e["id"]: e for e in entries}
        self.term_counts = [Counter(search_terms(f"{e['topic']} {e['text']}")) for e in entries]
        self.lengths = [sum(c.values()) for c in self.term_counts]
        self.avg_length = sum(self.lengths) / len(entries)
        containing = Counter(term for counts in self.term_counts for term in counts)
        n = len(entries)
        self.idf = {t: math.log(1 + (n - df + 0.5) / (df + 0.5)) for t, df in containing.items()}

    def known(self, term):
        """The KB's own word for a misspelt one: "leek" (from "leeking") -> "leak". Same first letter,
        both at least 4 letters ("hota" is Hinglish, not "hot"), one common slip (see is_typo).
        Otherwise the term itself."""
        if term in self.idf or len(term) < 4:
            return term
        return next((k for k in sorted(self.idf) if len(k) >= 4 and k[0] == term[0] and is_typo(term, k)), term)

    def rank(self, question):
        """All entries with a non-zero score, best first, as (score, entry)."""
        terms = with_synonyms(self.known(t) for t in search_terms(question))  # fix typos first, then add synonyms
        scored = []
        for entry, counts, length in zip(self.entries, self.term_counts, self.lengths):
            norm = K1 * (1 - B + B * length / self.avg_length)
            score = sum(self.idf[t] * counts[t] * (K1 + 1) / (counts[t] + norm)
                        for t in terms if t in counts)
            if score:
                scored.append((score, entry))
        return sorted(scored, key=lambda pair: -pair[0])

    def search(self, question, pin=()):
        """Return (entries, confident). `pin` = ids that must be included, e.g. health-safety.

        confident=False means "the search found nothing convincing"; the caller then sends
        the whole KB, so a retrieval miss costs tokens but never costs a wrong answer.
        """
        parts = [p for p in re.split(r"[?!.]+|\balso\b", question, flags=re.I) if search_terms(p)]
        rankings = [r for r in (self.rank(p) for p in parts or [question]) if r]
        best = max((r[0][0] for r in rankings), default=0)
        chosen = [self.by_id[i] for i in pin]
        # First the best match of every sentence, if it is a real match, so a two-part question gets
        # entries for both parts. Then the strongest of the rest, whichever sentence they came from,
        # so a chatty sentence ("i can't sleep after 2pm") cannot push out what the question needs.
        for ranking in rankings:
            score, entry = ranking[0]
            if score >= MIN_SCORE and entry not in chosen:
                chosen.append(entry)
        for score, entry in sorted((pair for ranking in rankings for pair in ranking), key=lambda pair: -pair[0]):
            if score >= KEEP_RATIO * best and entry not in chosen:
                chosen.append(entry)
        return chosen[: TOP_K + len(pin)], best >= MIN_SCORE
