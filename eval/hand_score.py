"""Blind hand scoring: a human marks the baseline and mine answers without knowing which is which.

    python -m eval.hand_score        # g = good, b = bad, s = skip, q = save and quit

Run 1 of both versions is shuffled together (30 answers). Progress is saved after every key.
"""
import json
import random

import llm
from eval.judge import answer_key, load_expected

RESULTS = llm.ROOT / "results"
STORE = RESULTS / "hand_scores.json"


def main():
    expected = load_expected()
    scores = json.loads(STORE.read_text(encoding="utf-8")) if STORE.exists() else {}
    items = {}
    for name in ("baseline", "mine"):
        for row in json.loads((RESULTS / f"{name}.run1.json").read_text(encoding="utf-8")):
            items[answer_key(row["question"], row["answer"])] = row
    todo = [k for k in items if k not in scores]
    random.Random(7).shuffle(todo)
    for i, key in enumerate(todo, 1):
        row = items[key]
        print(f"\n[{i}/{len(todo)}] QUESTION: {row['question']}\nEXPECTED: {expected[row['n']]}\n\nANSWER: {row['answer']}\n")
        choice = ""
        while choice not in ("g", "b", "s", "q"):
            choice = input("good / bad / skip / quit (g/b/s/q): ").strip().lower()
        if choice == "q":
            break
        if choice != "s":
            note = input("why bad? ") if choice == "b" else ""
            scores[key] = {"good": choice == "g", "note": note}
            STORE.write_text(json.dumps(scores, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"scored {sum(k in scores for k in items)}/{len(items)}. Now run: python -m eval.report")


if __name__ == "__main__":
    main()
