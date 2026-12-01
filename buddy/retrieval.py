"""BM25 keyword search over the knowledge base, written from scratch.

BM25 scores an entry higher when it contains the question's RARE words (idf), with
diminishing returns for repeats (K1) and a penalty for long entries (B).
"""
import glob
import math
import re
from collections import Counter

import yaml

from buddy.text import ROOT, expanded_terms, search_terms

K1, B = 1.5, 0.75
TOP_K = 3
KEEP_RATIO = 0.35   # drop entries scoring below 35% of the best match
MIN_SCORE = 2.0     # below this we do not trust the search at all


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

    def rank(self, question):
        """All entries with a non-zero score, best first, as (score, entry)."""
        terms = expanded_terms(question)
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
        # Take the best match of every sentence first, then the second best, and so on, so a
        # two-part question gets entries for both parts.
        for position in range(TOP_K):
            for ranking in rankings:
                if position < len(ranking):
                    score, entry = ranking[position]
                    if score >= KEEP_RATIO * ranking[0][0] and entry not in chosen:
                        chosen.append(entry)
        return chosen[: TOP_K + len(pin)], best >= MIN_SCORE
