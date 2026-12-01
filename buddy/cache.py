"""Answer cache for repeated and near-identical questions.

Near-identical means: same words in the same order once case, punctuation, plurals and
fillers ("hi", "please", "the") are removed. Deliberately NOT similarity based: "before
opening" and "after opening" are 95% similar and have opposite answers.
"""
import hashlib
import re
import time
from collections import OrderedDict

from buddy.text import stem, words

FILLER_PHRASES = re.compile(r"\b(can|could) you (please |pls )?(tell|help) me\b|\bi want(ed)? to know\b", re.I)
FILLERS = {"a", "an", "the", "is", "are", "do", "does", "hi", "hello", "hey", "please", "pls",
           "kindly", "thanks", "thank", "you", "bhai", "yaar", "ji", "sir", "madam", "team"}


def cache_key(question):
    cleaned = FILLER_PHRASES.sub(" ", question)
    return " ".join(stem(w) for w in words(cleaned) if w not in FILLERS)


class AnswerCache:
    """LRU + TTL. The KB version is part of the key, so editing the KB drops old answers."""

    def __init__(self, kb_text, max_size=1000, ttl_s=24 * 3600, clock=time.time):
        self.version = hashlib.sha256(kb_text.encode("utf-8")).hexdigest()[:12]
        self.max_size, self.ttl_s, self.clock = max_size, ttl_s, clock
        self._items = OrderedDict()

    def get(self, question):
        key = (self.version, cache_key(question))
        item = self._items.get(key)
        if item is None:
            return None
        stored_at, value = item
        if self.clock() - stored_at > self.ttl_s:
            del self._items[key]
            return None
        self._items.move_to_end(key)
        return value

    def put(self, question, value):
        key = (self.version, cache_key(question))
        self._items[key] = (self.clock(), value)
        self._items.move_to_end(key)
        while len(self._items) > self.max_size:
            self._items.popitem(last=False)
