"""Runs every version on the 15 questions and stores raw results in results/.

    python -m eval.run                 # everything (about 15-20 min on Groq's free tier)
    python -m eval.run --only mine     # one version

Rules that keep the comparison fair:
- Baseline and mine are interleaved question by question, so both see the same network.
- Rate-limit waits happen outside the timer (llm.with_retry), so they never count as latency.
- Same temperature, token cap and reasoning effort for every version (llm.chat).
- Every repeat starts with an EMPTY answer cache, so repeats are never served for free.
- Every run of every version uses its own token cap, so the provider cannot replay an earlier
  answer (see llm.extra_output_tokens). A replay that still happens is recorded and reported.
- A version that would only repeat another one is left out: see pointless().
"""
import argparse
import json
import random
import time

import baseline
import brew_buddy
import llm
from buddy import decide
from buddy.cache import AnswerCache

RESULTS = llm.ROOT / "results"


def run_mine(levers):
    def run(question, state):
        cache = state.setdefault("cache", AnswerCache("eval"))
        return brew_buddy.answer(question, levers=frozenset(levers), cache=cache)
    return run


def run_baseline(question, state):
    return baseline.answer(question) | {"source": "llm", "tier": "big", "kb_ids": ["all"]}


def run_baseline_small(question, state):
    """The laziest possible saving: same prompt, whole KB, just the small model."""
    start = time.time()
    text, tok_in, tok_out = llm.chat(baseline.SYSTEM_PROMPT.format(kb=baseline.load_kb()), question, tier="small")
    return {"question": question, "answer": text, "input_tokens": tok_in, "output_tokens": tok_out,
            "latency_s": round(time.time() - start, 3), "source": "llm", "tier": "small", "kb_ids": ["all"]}


# name -> (how to run it, repeats). Each lever is added on top of the previous row.
VERSIONS = {
    "baseline": (run_baseline, 3),
    "mine": (run_mine(brew_buddy.ALL_LEVERS - {"decider"}), 3),
    "baseline_small": (run_baseline_small, 1),
    "step1_retrieval": (run_mine({"retrieval"}), 1),
    "step2_concise": (run_mine({"retrieval", "concise"}), 1),
    "step3_routing": (run_mine({"retrieval", "concise", "routing"}), 1),
    "step4_skip": (run_mine({"retrieval", "concise", "routing", "skip"}), 1),
    "mine_jev": (run_mine(brew_buddy.ALL_LEVERS), 3),
}


def load_questions():
    lines = (llm.ROOT / "eval" / "questions.txt").read_text(encoding="utf-8").splitlines()
    return [q.strip() for q in lines if q.strip()]


def ask(run, question, state):
    llm.last_call.clear()
    row = llm.with_retry(run, question, state)
    row.setdefault("decider_tokens", 0)
    row["cached_tokens"] = llm.last_call.get("cached_tokens", 0)
    row["finish_reason"] = llm.last_call.get("finish_reason")
    row["replayed"] = llm.last_call.get("replayed", False)
    row["model"] = llm.last_call.get("model")
    return row


def pointless():
    """Versions that would only repeat another one, with the reason."""
    skip = {}
    if llm.MODELS["small"]["id"] == llm.MODELS["big"]["id"]:
        reason = "small and big are the same model"
        skip.update(baseline_small=reason, step3_routing=reason)
    if decide.decide("How do I store coffee beans?", brew_buddy.APPROVED.intents) is None:
        skip["mine_jev"] = "Jev is not available (no key, refused, or down)"
    return skip


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", nargs="*", choices=list(VERSIONS))
    skip = pointless()
    for name, reason in skip.items():
        print(f"leaving out {name}: {reason}")
    names = [n for n in parser.parse_args().only or list(VERSIONS) if n not in skip]
    RESULTS.mkdir(exist_ok=True)
    first_cap = random.randrange(1, 200)  # so that a later session does not hit this session's replays
    questions = load_questions()
    for repeat in range(1, max(VERSIONS[n][1] for n in names) + 1):
        active = [n for n in names if VERSIONS[n][1] >= repeat]
        states = {n: {} for n in active}
        rows = {n: [] for n in active}
        for i, question in enumerate(questions, 1):
            for name in active:  # interleaved
                llm.extra_output_tokens = first_cap + 10 * repeat + list(VERSIONS).index(name)
                rows[name].append({"n": i, "run": repeat} | ask(VERSIONS[name][0], question, states[name]))
            print(f"run {repeat} question {i}/{len(questions)}", flush=True)
        for name in active:
            path = RESULTS / f"{name}.run{repeat}.json"
            path.write_text(json.dumps(rows[name], indent=2, ensure_ascii=False), encoding="utf-8")
    print("done:", ", ".join(names))


if __name__ == "__main__":
    main()
