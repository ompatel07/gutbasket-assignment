"""Approved answers: fixed, human-approved replies to common questions, so no chat model is needed.

Two safety rules:
- Fail closed. A message matches only if EVERY word is known for that answer. One unknown word
  ("freezer", "without", "500") sends the message on to the chat model.
- Never stale. Each answer is locked to the text of the KB entries it came from. If an entry is
  edited, its answers switch off until a person re-approves them.
"""
import hashlib
import json
import re
import sys

import yaml

from buddy.text import ROOT, looks_hinglish, words

CONFIG = ROOT / "config" / "answers.yaml"
LOCK = ROOT / "config" / "answers.lock.json"
DAILY_BREW = re.compile(r"\bdaily brew\b", re.I)  # the brand name says nothing about the intent


def kb_hashes(entries):
    return {e["id"]: hashlib.sha256(e["text"].encode("utf-8")).hexdigest()[:12] for e in entries}


class ApprovedAnswers:
    def __init__(self, entries, config=None, lock=None):
        config = config or yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
        lock = lock if lock is not None else json.loads(LOCK.read_text(encoding="utf-8"))
        current = kb_hashes(entries)
        self._fresh_ids = {k for k in current if lock.get(k) == current[k]}
        self.glue = set(config["glue"])
        for intent in config["intents"]:  # YAML reads bare on/off/no as booleans: refuse them
            bad = [w for w in [*self.glue, *intent["also"], *sum(intent["must"], [])] if not isinstance(w, str)]
            if bad:
                raise ValueError(f"{intent['id']}: put quotes around {bad} in answers.yaml")
        self.intents, self.disabled = [], []
        for intent in config["intents"]:
            (self.intents if self.is_fresh(intent["kb"]) else self.disabled).append(intent)
        self.by_id = {i["id"]: i for i in self.intents}

    def is_fresh(self, kb_ids):
        """True if these entries still say what they said when a person approved the answers."""
        return self._fresh_ids.issuperset(kb_ids)

    def _fits(self, intent, tokens):
        groups = [set(group) for group in intent["must"]]
        known = self.glue.union(intent["also"], *groups)
        return tokens <= known and all(tokens & group for group in groups)

    def match(self, message):
        """The one intent that fits, or None (no match, or more than one)."""
        tokens = set(words(DAILY_BREW.sub(" ", message)))
        fitting = [i for i in self.intents if self._fits(i, tokens)]
        return fitting[0] if len(fitting) == 1 else None

    @staticmethod
    def reply(intent, message):
        return intent["hinglish" if looks_hinglish(message) else "en"]


if __name__ == "__main__":
    from buddy.retrieval import load_entries
    entries = load_entries()
    if "--approve" in sys.argv:
        LOCK.write_text(json.dumps(kb_hashes(entries), indent=1) + "\n", encoding="utf-8", newline="\n")
        print("Locked to the current KB. Only do this after reading every answer whose entry changed.")
    else:
        answers = ApprovedAnswers(entries)
        print(len(answers.intents), "active;", "switched off:", [i["id"] for i in answers.disabled] or "none")
