"""LLM judge (bonus). Marks answers good / bad against eval/expected.md, or the "good" line of eval/blind.yaml.

    python -m eval.judge

- The judge is a different model family (Qwen) from the answering models (GLM), to limit
  self-preference, and it is never told which version wrote the answer.
- Verdicts are stored by question + answer text, so identical answers get identical verdicts
  and an interrupted run continues where it stopped.
- The judge is a second opinion. eval/hand_score.py (blind, by a human) is the score that counts.
"""
import argparse
import hashlib
import json
import re
import time

import requests

import llm
from buddy.retrieval import load_entries

RESULTS = llm.ROOT / "results"
ROLES = ("judge", "judge_backup")  # config/models.json. The backup is used only if the judge does not answer


def store_path(role):
    """Each judge model keeps its own verdicts, so two judges are never mixed in one score."""
    return RESULTS / f"judge_{re.sub(r'[^a-z0-9.-]', '-', llm.MODELS[role]['id'].lower())}.json"


def load_verdicts(role):
    if role not in llm.MODELS:
        return {}
    path = store_path(role)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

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


def judge(question, expected, answer, kb, role="judge"):
    for _ in range(3):  # Kimi-K3 sometimes replies with nothing; ask again (a new cap, so it is not a replay)
        reply, tok_in, tok_out = llm.chat(PROMPT.format(kb=kb, expected=expected),
                                          f"QUESTION: {question}\n\nANSWER: {answer}", tier=role)
        match = re.search(r"\{.*\}", reply, re.S)
        if match:
            break
        llm.extra_output_tokens += 1
    else:
        raise ValueError(f"judge did not return JSON: {reply[:200]}")
    verdict = json.loads(match.group())
    return {"good": bool(verdict["good"]), "why": verdict.get("why", ""),
            "input_tokens": tok_in, "output_tokens": tok_out}


def answers_now(role):
    """True if the role's model answers a fresh one-line request (fresh, so it cannot be a replay)."""
    try:
        llm.chat("Reply with OK.", f"Check {time.time()}", tier=role)
        return True
    except (llm.RateLimited, requests.RequestException):
        return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--role", choices=ROLES, help="default: the judge, or the backup if the judge does not answer")
    parser.add_argument("--folder", nargs="*", help="only these folders of results/, e.g. . blind2_test (default: all)")
    args = parser.parse_args()
    role = args.role or next((r for r in ROLES if answers_now(r)), None)
    if not role:
        raise SystemExit("Neither the judge nor the backup judge answers. Try again later.")
    print("judging with", llm.MODELS[role]["id"], flush=True)
    expected = load_expected()
    kb = "\n".join(f"- {e['text']}" for e in load_entries())
    store, path_out = load_verdicts(role), store_path(role)
    paths = ([p for f in args.folder for p in sorted((RESULTS / f).glob("*.run*.json"))] if args.folder
             else sorted(RESULTS.rglob("*.run*.json")))
    for path in paths:
        for row in json.loads(path.read_text(encoding="utf-8")):
            key = answer_key(row["question"], row["answer"])
            if key not in store:
                wanted = row.get("expected") or expected[row["n"]]  # older result files have no "expected"
                store[key] = llm.with_retry(judge, row["question"], wanted, row["answer"], kb, role)
                path_out.write_text(json.dumps(store, indent=2, ensure_ascii=False), encoding="utf-8")
        print("judged", path.name, flush=True)


if __name__ == "__main__":
    main()
