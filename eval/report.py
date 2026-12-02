"""Turns raw results into the README table. No number in the README table is typed by hand.

    python -m eval.report      # rewrites the block between the RESULTS markers in README.md
                               # and writes public/results.json and public/samples.json for the chat page
"""
import json
import re
from statistics import mean, median

import yaml

import llm
from eval.judge import ROLES as JUDGE_ROLES
from eval.judge import answer_key, load_verdicts
from eval.offline import check_approved, check_cache, check_free, check_routing
from eval.run import load_questions as run_questions

RESULTS = llm.ROOT / "results"
LABELS = {
    "baseline": "Baseline (whole KB, big model)",
    "mine": "Mine (+ approved answers, all free layers, cache)",
    "mine_jev": "Mine + Jev decision model",
    "baseline_thinking": "Baseline with the provider's default thinking on",
    "baseline_small": "Baseline prompt, small model only",
    "step1_retrieval": "+ retrieval",
    "step2_concise": "+ short-answer rules",
    "step3_routing": "+ model routing",
    "step4_skip": "+ fixed order-status reply",
}


def load(name):
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(RESULTS.glob(f"{name}.run*.json"))]


def load_store(filename):
    path = RESULTS / filename
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def all_answer_keys():
    return {answer_key(r["question"], r["answer"]) for p in RESULTS.rglob("*.run*.json")
            for r in json.loads(p.read_text(encoding="utf-8"))}


def chosen_judge(rows=None):
    """(verdicts, model id) of ONE judge for a table, so baseline and mine are never marked by different
    judges: the first judge (Qwen, then the backup) that marked every answer in it, else the one that marked
    the most. Without rows: every answer in results/."""
    keys = all_answer_keys() if rows is None else {answer_key(r["question"], r["answer"]) for r in rows}
    stores = [(load_verdicts(role), llm.MODELS[role]["id"]) for role in JUDGE_ROLES if role in llm.MODELS]
    complete = [s for s in stores if keys <= set(s[0])]
    return complete[0] if complete else max(stores, key=lambda s: len(keys & set(s[0])))


def judges_agree():
    """(agreed, both) on the answers marked by the judge and the backup judge."""
    a, b = (load_verdicts(role) for role in JUDGE_ROLES)
    both = set(a) & set(b)
    return sum(a[k]["good"] == b[k]["good"] for k in both), len(both)


def count_good(rows, store):
    """(good, scored) for one run."""
    verdicts = [store.get(answer_key(r["question"], r["answer"])) for r in rows]
    verdicts = [v for v in verdicts if v]
    return sum(v["good"] for v in verdicts), len(verdicts)


def known_prices():
    """Model id -> price, from the active config first, then the other configs (for experiments)."""
    prices = {}
    paths = sorted((llm.ROOT / "config").glob("models*.json")) + sorted((llm.ROOT / "config" / "experiments").glob("*.json"))
    for config in [llm.MODELS] + [json.loads(p.read_text(encoding="utf-8")) for p in paths]:
        for role in [r for r in ("baseline", "big", "small", "spare", "judge", "judge_backup", "writer") if r in config]:
            prices.setdefault(config[role]["id"], config[role]["usd_per_million"])
    return prices


PRICES = known_prices()


def row_cost(row, use_cache_discount):
    decider = llm.cost_inr("decider", row["decider_tokens"], 0)
    if not row["tier"]:
        return decider  # fixed reply or our own answer cache: no chat model call
    cached = row["cached_tokens"] if use_cache_discount else 0
    price = PRICES.get(row.get("model")) or llm.MODELS[row["tier"]]["usd_per_million"]
    usd = ((row["input_tokens"] - cached) * price["input"] + cached * price["cached_input"]
           + row["output_tokens"] * price["output"]) / 1_000_000
    return decider + usd * llm.MODELS["usd_inr"]


def judge_15():
    """The one judge for every row of the 15-question tables."""
    return chosen_judge([r for name in LABELS for run in load(name) for r in run])


def summarise(name, judge=None):
    runs = load(name)
    if not runs:
        return None
    rows = [r for run in runs for r in run]
    llm_rows = [r for r in rows if r["tier"]]
    judge, hand = judge if judge is not None else judge_15()[0], load_store("hand_scores.json")
    return {
        "version": name, "label": LABELS[name], "runs": len(runs),
        "avg_input_tokens": round(mean(r["input_tokens"] for r in rows), 1),
        "avg_output_tokens": round(mean(r["output_tokens"] for r in rows), 1),
        "cost_per_1000_inr": round(1000 * mean(row_cost(r, False) for r in rows), 2),
        "cost_per_1000_inr_provider_cache": round(1000 * mean(row_cost(r, True) for r in rows), 2),
        "avg_latency_s": round(mean(r["latency_s"] for r in rows), 2),
        "median_latency_s": round(median(r["latency_s"] for r in rows), 2),
        "avg_latency_llm_only_s": round(mean(r["latency_s"] for r in llm_rows), 2) if llm_rows else 0,
        "llm_calls_per_15": round(len(llm_rows) / len(runs), 1),
        "truncated": sum(r["finish_reason"] == "length" for r in rows),
        "replayed": sum(bool(r.get("replayed")) and r["latency_s"] < llm.REPLAY_SECONDS for r in rows),  # older rows: same rule
        "models": sorted({r["model"] for r in rows if r.get("model")}),
        "judge_by_run": [count_good(run, judge) for run in runs],
        "hand_run1": count_good(runs[0], hand),
    }


def fmt_score(good, scored):
    return f"{good}/15" if scored == 15 else ("not scored yet" if not scored else f"{good}/{scored} scored so far")


def judge_text(s):
    scores = [fmt_score(*pair) for pair in s["judge_by_run"]]
    return scores[0] if len(set(scores)) == 1 else ", ".join(scores)


def agreement():
    judge, hand = judge_15()[0], load_store("hand_scores.json")
    both = [k for k in hand if k in judge]
    return sum(hand[k]["good"] == judge[k]["good"] for k in both), len(both)


def has_cache_discount():
    prices = [llm.MODELS[tier]["usd_per_million"] for tier in ("big", "small")]
    return any(p["cached_input"] < p["input"] for p in prices)


def build_markdown(summaries):
    by = {s["version"]: s for s in summaries}
    out = ["| Version | Avg input tokens | Avg output tokens | Est. cost per 1,000 questions (₹) | Avg latency (s) | Good answers, by hand | Good answers, LLM judge |",
           "|---|---|---|---|---|---|---|"]
    for name in ("baseline", "mine", "mine_jev"):
        s = by.get(name)
        if s:
            out.append(f"| **{s['label']}** | {s['avg_input_tokens']} | {s['avg_output_tokens']} | {s['cost_per_1000_inr']} | "
                       f"{s['avg_latency_s']} | {fmt_score(*s['hand_run1'])} | {judge_text(s)} |")
    if "baseline" in by and "mine" in by:
        b, m = by["baseline"], by["mine"]
        saving = lambda key: f"{100 * (1 - m[key] / b[key]):.0f}%"
        with_cache = (f", and **{saving('cost_per_1000_inr_provider_cache')}** (₹{b['cost_per_1000_inr_provider_cache']} to "
                      f"₹{m['cost_per_1000_inr_provider_cache']}) once the provider's own prompt-cache discount is included")
        out += ["", f"**Cost saving: {saving('cost_per_1000_inr')}** at list price"
                    f"{with_cache if has_cache_discount() else ' (this provider lists no prompt-cache discount)'}. "
                    f"Models: {', '.join(sorted(set(b['models'] + m['models'])))}. "
                    f"Latency on LLM calls only (fixed replies excluded): "
                    f"{b['avg_latency_llm_only_s']} s vs {m['avg_latency_llm_only_s']} s. "
                    f"Chat model calls per 15 questions: {b['llm_calls_per_15']} vs {m['llm_calls_per_15']}. "
                    f"Each version ran {b['runs']} times; {b['truncated'] + m['truncated']} answers were cut off and "
                    f"{b['replayed'] + m['replayed']} were replays by the provider."]
        out.append(f"LLM judge for every 15-question score: {judge_15()[1]}.")
        agreed, both = agreement()
        if both:
            out.append(f"Human and judge agreed on {agreed} of {both} answers.")
    ladder = [n for n in ("baseline", "baseline_thinking", "baseline_small", "step1_retrieval", "step2_concise", "step3_routing", "step4_skip", "mine", "mine_jev") if n in by]
    if len(ladder) > 2:
        note = "; the default-thinking and small-model rows are separate alternatives to the baseline"
        out += ["", f"What each lever is worth (each row adds to the one above{note}):", "",
                "| Version | Avg in | Avg out | ₹ per 1,000 | ₹ per 1,000 with provider cache | Latency (s) | Judge |", "|---|---|---|---|---|---|---|"]
        for name in ladder:
            s = by[name]
            out.append(f"| {s['label']} | {s['avg_input_tokens']} | {s['avg_output_tokens']} | {s['cost_per_1000_inr']} | "
                       f"{s['cost_per_1000_inr_provider_cache']} | {s['avg_latency_s']} | {judge_text(s)} |")
    out += ["", "Parts that run without an LLM:", "", "| Test set | Skip decision | Medical flag | KB entries found | Confident misses | Answered free | Wrong free replies |", "|---|---|---|---|---|---|---|"]
    for title, filename in (("Own holdout (same author as the rules, so optimistic)", "holdout.yaml"),
                            ("Fresh set 1 (labels by the writer model, not checked by a person)", "blind.yaml"),
                            ("Fresh set 2 (labels by the writer model, not checked by a person)", "blind2.yaml")):
        path = llm.ROOT / "eval" / filename
        if path.exists():
            r, _ = check_routing(path)
            free, _ = check_free(path)
            n = r["questions"]
            out.append(f"| {title} | {r['skip_correct']}/{n} | {r['medical_correct']}/{n} | {r['entries_found']} | {r['confident_misses']} | {free['free']}/{n} | {free['wrong']} |")
    cache, _ = check_cache()
    out.append("")
    approved, _ = check_approved()
    out.append(f"Approved answers: {approved['matched']} intended messages matched, {approved['wrong']} wrong fixed replies on {approved['of']} look-alikes.")
    out.append("")
    out.append(f"Answer cache: {cache['hits']} near-identical pairs matched, {cache['false_hits']} false matches on {cache['of']} look-alike pairs.")
    return "\n".join(out)


def blind_line(label, rows, judge):
    good, scored = count_good(rows, judge)
    free = sum(not r["tier"] for r in rows)
    retried = sum(r.get("provider_errors", 0) for r in rows)
    models = ", ".join(sorted({r["model"] for r in rows if r.get("model")})) or "none"
    return (f"| {label} | {models} | {mean(r['input_tokens'] for r in rows):.1f} | {mean(r['output_tokens'] for r in rows):.1f} | "
            f"{1000 * mean(row_cost(r, False) for r in rows):.2f} | {mean(r['latency_s'] for r in rows):.2f} | "
            f"{free}/{len(rows)} | {good}/{len(rows)}{'' if scored == len(rows) else f' ({scored} judged)'} | {retried} |")


def blind_markdown():
    """Tables for the fresh questions in eval/blind.yaml: the unseen test half, then the dev experiments."""
    out = []
    header =["| Version | Models | Avg in | Avg out | ₹ per 1,000 | Avg latency (s) | Answered free | Good, LLM judge | Provider errors retried |",
              "|---|---|---|---|---|---|---|---|---|"]
    sets = [("blind2", "**Fresh questions, set 2: the result.** The test half of a second set (`eval/blind2.yaml`) that a Qwen "
                       "model wrote from the KB alone, after all changes were made, and that was not read before this run. One run each:"),
            ("blind", "Fresh questions, set 1 (`eval/blind.yaml`), test half. Measured once; reading these answers led to three "
                      "more fixes (missing facts, returns policy, order-status times), so 'Mine' here is the version before them:")]
    for name, title in sets:
        paths = {v: RESULTS / f"{name}_test" / f"{v}.run1.json" for v in ("baseline", "baseline_small", "mine")}
        if paths["baseline"].exists() and paths["mine"].exists():
            rows = {v: json.loads(p.read_text(encoding="utf-8")) for v, p in paths.items() if p.exists()}
            judge, judge_id = chosen_judge([r for v in rows for r in rows[v]])
            out += ["", f"{title.rstrip(':')} LLM judge: {judge_id}.", ""] + header + [blind_line(LABELS[v], rows[v], judge) for v in rows]
    dev = sorted((RESULTS / "blind_dev").glob("*.run1.json"))
    if dev:
        out += ["", "Choosing the setup on the other half (dev), which could be read while tuning. `mixed` = GLM-5.1 for "
                    "medical, complaints and multi-part questions (`config/experiments/glm51-for-hard.json`), `flash` = "
                    "GLM-5.3-Flash for everything, `flash-think` = Flash with its default thinking for those questions. "
                    "v1 first try (GLM-5.1 thinking on), v2 + the hand-over rule, v3 + typo-tolerant search with up to 5 "
                    "entries, v4 + \"add nothing the KB does not state\", v5 + returns policy pinned and order-status times, "
                    "v6 MiniMax-M3, v7 + more free replies, 4 entries and shorter rules, v8 + 3 entries and at most 50 words. "
                    "`baseline-mixed` is the baseline with thinking on:", ""] + header
        dev_rows = {p: json.loads(p.read_text(encoding="utf-8")) for p in dev}
        judge, judge_id = chosen_judge([r for rows in dev_rows.values() for r in rows])
        out += [blind_line(p.name.removesuffix(".run1.json"), rows, judge) for p, rows in dev_rows.items()]
        out += backup_dev_table(judge_id, header)
    return "\n".join(out)


def backup_dev_table(main_judge_id, header):
    """The dev runs that the other judge marked completely, in a table of their own (never mixed)."""
    for role in JUDGE_ROLES:
        if role not in llm.MODELS or llm.MODELS[role]["id"] == main_judge_id:
            continue
        verdicts = load_verdicts(role)
        files = sorted((RESULTS / "blind_dev").glob("*.run1.json")) + sorted((RESULTS / "blind2_dev").glob("*.run1.json"))
        complete = [(p, rows) for p in files for rows in [json.loads(p.read_text(encoding="utf-8"))]
                    if all(answer_key(r["question"], r["answer"]) in verdicts for r in rows)]
        if complete:
            return (["", f"The dev runs that {llm.MODELS[role]['id']} marked completely (the later ones), in their own table:", ""]
                    + header + [blind_line(f"{p.parent.name.replace('_dev', '')}: {p.name.removesuffix('.run1.json')}", rows, verdicts)
                                for p, rows in complete])
    return []


def samples():
    """Questions for the chat page's "random test question" button: the 15 questions and the dev halves
    of the fresh sets, each with what a good answer contains, so a person can check the reply."""
    out = [{"q": q, "good": good, "set": "the 15 questions"} for q, good in run_questions()]
    for name in ("blind", "blind2"):
        path = llm.ROOT / "eval" / f"{name}.yaml"
        if path.exists():
            rows = yaml.safe_load(path.read_text(encoding="utf-8"))
            out += [{"q": r["q"], "good": r["good"], "set": f"fresh {name} (dev half)"} for r in rows if r["split"] == "dev"]
    return out


def main():
    judge = judge_15()[0]
    summaries = [s for s in (summarise(n, judge) for n in LABELS) if s]
    markdown = (build_markdown(summaries) if summaries else "_Not measured yet._") + blind_markdown()
    readme = llm.ROOT / "README.md"
    if readme.exists():
        text = readme.read_text(encoding="utf-8")
        block = f"<!-- RESULTS:START -->\n{markdown}\n<!-- RESULTS:END -->"
        text = re.sub(r"<!-- RESULTS:START -->.*?<!-- RESULTS:END -->", lambda _: block, text, flags=re.S)
        readme.write_text(text, encoding="utf-8", newline="\n")
    public = llm.ROOT / "public"
    if public.exists():
        (public / "results.json").write_text(json.dumps(summaries, indent=2, ensure_ascii=False), encoding="utf-8")
        (public / "samples.json").write_text(json.dumps(samples(), indent=1, ensure_ascii=False), encoding="utf-8")
    print(markdown)


if __name__ == "__main__":
    main()
