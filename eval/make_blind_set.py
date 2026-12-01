"""Writes eval/blind.yaml: customer messages from a model that has seen ONLY the KB, not our rules.

    python -m eval.make_blind_set

Why: eval/holdout.yaml was written by the same AI session that wrote the router, so its perfect
score proves little. This set is independent of the rules. The labels are the model's own and
must be read and corrected by a human once; corrections are listed at the top of blind.yaml.
"""
import json
import re

import yaml

import llm
from buddy.retrieval import load_entries

PROMPT = """You are writing test data for a customer assistant of Daily Brew, an Indian coffee brand.
This is its whole knowledge base:
{kb}

Write {n} realistic customer messages of this kind: {kind}
Vary the wording a lot: typos, lower case, short and long, some Hinglish in Latin script. Do not copy KB wording.

For each message give:
- q: the message
- skip: true only if the customer ONLY wants to know where their order is or when it will arrive
- medical: true if a health condition, pregnancy, medicine, child or body symptom is involved
- needs: list of KB ids required to answer (empty if the KB cannot answer or skip is true)

Reply with a JSON array only."""

KINDS = [
    (10, "only asking where their order is, or complaining that it has not arrived"),
    (10, "about an order but NOT its status: refund, wrong item, cancel, payment, or two things in one message"),
    (10, "health or medical related, direct and indirect"),
    (20, "ordinary questions answered by the knowledge base, across all topics"),
]


def main():
    entries = load_entries()
    kb = "\n".join(f"{e['id']} ({e['topic']}): {e['text']}" for e in entries)
    known = {e["id"] for e in entries}
    rows = []
    for n, kind in KINDS:
        text, *_ = llm.with_retry(llm.chat, PROMPT.format(kb=kb, n=n, kind=kind), "Write the messages now.", tier="writer")
        for row in json.loads(re.search(r"\[.*\]", text, re.S).group()):
            rows.append({"q": row["q"], "skip": bool(row["skip"]), "medical": bool(row["medical"]),
                         "needs": [i for i in row["needs"] if i in known]})
    path = llm.ROOT / "eval" / "blind.yaml"
    header = f"# Written by {llm.MODELS['writer']['id']} via eval/make_blind_set.py. It saw only the KB.\n"
    path.write_text(header + yaml.safe_dump(rows, allow_unicode=True, sort_keys=False, width=200), encoding="utf-8")
    print(len(rows), "messages ->", path)


if __name__ == "__main__":
    main()
