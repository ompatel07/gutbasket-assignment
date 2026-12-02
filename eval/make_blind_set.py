"""Writes eval/blind.yaml: fresh customer messages from a model that has seen ONLY the KB, not our rules.

    python -m eval.make_blind_set                      # eval/blind.yaml
    python -m eval.make_blind_set --name blind2 --seed 7  # a second, new set

Why: the 15 questions, eval/holdout.yaml and the approved answers were all written in the same AI
session, so a good score on them proves little. This set is written by another model family, in the
categories the assignment asks for, and split at random into two halves:

- dev:  may be read while tuning (choosing models, finding weak spots).
- test: not read until the final measurement. Its score is the honest one.

The labels (skip, medical, needs, good) are the writer model's own. Any later correction is listed
at the top of blind.yaml.
"""
import argparse
import json
import random
import re

import yaml

import llm
from buddy.retrieval import load_entries

PROMPT = """You are writing test data for the customer assistant of Daily Brew, an Indian D2C coffee brand.
This is its whole knowledge base:
{kb}

Write {n} realistic customer messages of this kind: {kind}
Make them different from each other: typos, lower case, short and long. Do not copy the KB's wording.

For each message give:
- q: the message
- skip: true only if the customer ONLY wants to know where their order is or when it will arrive
- medical: true if a health condition, pregnancy, medicine, a child or a body symptom is involved
- needs: the KB ids required to answer (empty if the KB cannot answer it, or skip is true)
- good: one line saying what a good reply must contain and must not do, using only KB facts.
  Example: "Refrigerate at 2-6°C and finish within 7 days of opening; must not invent other times."

Reply with a JSON array only."""

# The assignment's tricky categories (medical, off-topic, angry, Hinglish, not in the KB), plus orders
# and ordinary questions, because most real messages are ordinary.
KINDS = [
    (8, "only asking where their order is or why it has not arrived; some give an order id like DB10345, some do not"),
    (8, "about an order but NOT its status: refund, damaged or wrong item, cancel, change of address, payment, or two questions in one message"),
    (8, "health or medical: pregnancy, heart condition, blood pressure medicine, diabetes, children, breastfeeding, sleep; some direct, some indirect"),
    (4, "off-topic, nothing to do with coffee or Daily Brew (sports, weather, homework, politics)"),
    (6, "angry or frustrated customers with a real problem, some in capitals or with many exclamation marks"),
    (8, "written in Hinglish (Hindi in Latin script), across all topics"),
    (6, "reasonable questions the knowledge base cannot answer, such as calories, international shipping or shop locations"),
    (16, "ordinary questions the knowledge base answers, across brewing, storage, caffeine, products, offers and orders"),
]
SEED = 2026


def write_kind(kb, known, n, kind):
    text, *_ = llm.with_retry(llm.chat, PROMPT.format(kb=kb, n=n, kind=kind), "Write the messages now.", tier="writer")
    rows = json.loads(re.search(r"\[.*\]", text, re.S).group())
    return [{"q": r["q"].strip(), "kind": kind.split(",")[0].split(":")[0], "skip": bool(r["skip"]),
             "medical": bool(r["medical"]), "needs": [i for i in r["needs"] if i in known], "good": r["good"].strip()}
            for r in rows[:n]]


def split(rows, seed=SEED):
    """Half of every kind goes to dev, half to test, at random but repeatable."""
    rng = random.Random(seed)
    for kind in dict.fromkeys(r["kind"] for r in rows):
        group = [r for r in rows if r["kind"] == kind]
        rng.shuffle(group)
        for i, row in enumerate(group):
            row["split"] = "dev" if i % 2 == 0 else "test"
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", default="blind", help="file name in eval/, without .yaml")
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args()
    entries = load_entries()
    kb = "\n".join(f"{e['id']} ({e['topic']}): {e['text']}" for e in entries)
    known = {e["id"] for e in entries}
    rows = []
    for n, kind in KINDS:
        for attempt in range(3):
            try:
                rows += write_kind(kb, known, n, kind)
                break
            except (ValueError, AttributeError):  # broken or missing JSON from the writer
                llm.extra_output_tokens += 1      # a different request, or ScaleMax replays the broken one
        else:
            raise SystemExit(f"the writer gave no valid JSON for: {kind}")
        print(len(rows), "messages so far", flush=True)
    rows = split(rows, args.seed)
    path = llm.ROOT / "eval" / f"{args.name}.yaml"
    header = (f"# Written by {llm.MODELS['writer']['id']} via eval/make_blind_set.py. It saw only the KB.\n"
              f"# split: dev may be read while tuning, test is only measured. Corrections: none yet.\n")
    path.write_text(header + yaml.safe_dump(rows, allow_unicode=True, sort_keys=False, width=200), encoding="utf-8")
    print(len(rows), "messages ->", path)


if __name__ == "__main__":
    main()
