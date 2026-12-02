"""LLM judge (bonus). Marks answers good / bad against eval/expected.md, or the "good" line of eval/blind.yaml.

    python -m eval.judge

- The judge is a different model family (Qwen) from the answering models (GLM), to limit
  self-preference, and it is never told which version wrote the answer.
- Verdicts are stored by question + answer text, so identical answers get identical verdicts
  and an interrupted run continues where it stopped.
- The judge is a second opinion. eval/hand_score.py (blind, by a human) is the score that counts.
"""
import hashlib
import json
import re

import llm
from buddy.retrieval import load_entries

RESULTS = llm.ROOT / "results"
STORE = RESULTS / "judge_verdicts.json"

PROMPT = """You check answers from a coffee company's customer assistant. Be strict and literal.

COMPANY FACTS (the only facts the assistant may state):
{kb}

A good answer to this question must satisfy: {expected}

Mark the answer BAD if any required point is missing, if it states a company fact that is not
in the facts above, if it gives medical advice, or if it invents an order status or a promise.
Wording, length and language (English or Hinglish) do not matter.

Reply with JSON only: {{"good": true or false, "why": "max 15 words"}}"""


def load_expected():
    text = (llm.ROOT / "eval" / "expected.md").read_text(encoding="utf-8")
    return {int(n): line for n, line in re.findall(r"^(\d+)\. (.+)$", text, re.M)}


def answer_key(question, answer):
    return hashlib.sha256(f"{question}\n{answer}".encode("utf-8")).hexdigest()[:16]


def judge(question, expected, answer, kb):
    reply, tok_in, tok_out = llm.chat(PROMPT.format(kb=kb, expected=expected),
                                      f"QUESTION: {question}\n\nANSWER: {answer}", tier="judge")
    match = re.search(r"\{.*\}", reply, re.S)
    if not match:
        raise ValueError(f"judge did not return JSON: {reply[:200]}")
    verdict = json.loads(match.group())
    return {"good": bool(verdict["good"]), "why": verdict.get("why", ""),
            "input_tokens": tok_in, "output_tokens": tok_out}


def main():
    expected = load_expected()
    kb = "\n".join(f"- {e['text']}" for e in load_entries())
    store = json.loads(STORE.read_text(encoding="utf-8")) if STORE.exists() else {}
    for path in sorted(RESULTS.rglob("*.run*.json")):
        for row in json.loads(path.read_text(encoding="utf-8")):
            key = answer_key(row["question"], row["answer"])
            if key not in store:
                wanted = row.get("expected") or expected[row["n"]]  # older result files have no "expected"
                store[key] = llm.with_retry(judge, row["question"], wanted, row["answer"], kb)
                STORE.write_text(json.dumps(store, indent=2, ensure_ascii=False), encoding="utf-8")
        print("judged", path.name, flush=True)


if __name__ == "__main__":
    main()
