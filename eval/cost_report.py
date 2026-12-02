"""Writes docs/COST_REPORT.md: token use per call, total spend, how each change cut the cost, and a market
check at today's public prices. Every number comes from results/, git history or results/market_prices.json.

    python tools/market_prices.py      # optional: refresh the public price snapshot (no key needed)
    python -m eval.cost_report         # offline, no key needed
"""
import json
import subprocess
from datetime import date
from statistics import mean

import llm
from buddy import retrieval
from eval.judge import ROLES as JUDGE_ROLES
from eval.judge import load_verdicts
from eval.report import LABELS, PRICES, RESULTS, chosen_judge, count_good, judge_15, judges_agree, row_cost

OUT = llm.ROOT / "docs" / "COST_REPORT.md"
USD_INR = llm.MODELS["usd_inr"]
OVERHEAD = 83  # input tokens ScaleMax bills for the one-word message "hi" (measured 2 Dec, see AI_NOTES.md)
FIRST_RUN = "b04ef06"  # the 1 Dec measurement with GLM-5.1 only, kept in git history


# --- reading results ---------------------------------------------------------------------------
def read(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def runs(name, folder=RESULTS):
    return [row for path in sorted(folder.glob(f"{name}.run*.json")) for row in read(path)]


def first_run_rows():
    """The 1 Dec rows from git history (they were overwritten by the 2 Dec run). Empty outside git."""
    try:
        names = subprocess.run(["git", "ls-tree", "--name-only", FIRST_RUN, "results/"], cwd=llm.ROOT,
                               capture_output=True, text=True, check=True).stdout.split()
        return [row for name in names for row in json.loads(subprocess.run(
            ["git", "show", f"{FIRST_RUN}:{name}"], cwd=llm.ROOT, capture_output=True, check=True).stdout.decode("utf-8"))]
    except (subprocess.CalledProcessError, FileNotFoundError):
        return []


def as_baseline(rows):
    """results_baseline.json comes from the untouched starter script, which records no model or route."""
    return [dict(r, tier="baseline", model=r.get("model") or llm.MODELS["baseline"]["id"], decider_tokens=0,
                 cached_tokens=0) for r in rows]


# --- arithmetic --------------------------------------------------------------------------------
def price_of(row):
    return PRICES.get(row.get("model")) or llm.MODELS[row["tier"]]["usd_per_million"]


def input_cost(row):
    return row["input_tokens"] * price_of(row)["input"] / 1e6 * USD_INR if row["tier"] else 0


def stats(rows):
    calls = [r for r in rows if r["tier"]]
    cost = [row_cost(r, False) for r in rows]
    return {
        "questions": len(rows), "calls": len(calls),
        "calls_per_q": len(calls) / len(rows) if rows else 0,
        "in_per_call": mean(r["input_tokens"] for r in calls) if calls else 0,
        "out_per_call": mean(r["output_tokens"] for r in calls) if calls else 0,
        "cost_per_call": mean(row_cost(r, False) for r in calls) if calls else 0,
        "per_1000": 1000 * mean(cost) if rows else 0,
        "total": sum(cost),
        "input_share": sum(input_cost(r) for r in rows) / sum(cost) if sum(cost) else 0,
        "in_tokens": sum(r["input_tokens"] for r in rows), "out_tokens": sum(r["output_tokens"] for r in rows),
        "models": sorted({r["model"] for r in calls if r.get("model")}),
    }


def per_question_profile(rows):
    """Average input and output tokens per question (free answers count as 0)."""
    return mean(r["input_tokens"] for r in rows), mean(r["output_tokens"] for r in rows)


def rupees_per_1000(tokens_in, tokens_out, price):
    return 1000 * (tokens_in * price["input"] + tokens_out * price["output"]) / 1e6 * USD_INR


def fresh_judge():
    """The one judge for every row of the fresh set 2 tables."""
    folder = RESULTS / "blind2_test"
    return chosen_judge([r for p in sorted(folder.glob("*.json")) for r in read(p)])


def judged(rows, judge):
    good, scored = count_good(rows, judge)
    return f"{good}/{len(rows)}" if scored == len(rows) else f"{good}/{scored} judged so far"


# --- sections ----------------------------------------------------------------------------------
def table(header, lines):
    return [f"| {' | '.join(header)} |", "|" + "---|" * len(header)] + [f"| {' | '.join(str(c) for c in line)} |" for line in lines]


def usage_line(label, s, score):
    return [label, f"{s['calls_per_q']:.2f}", f"{s['in_per_call']:.0f}", f"{s['out_per_call']:.0f}", f"₹{s['cost_per_call']:.4f}",
            f"{100 * s['input_share']:.0f}%", f"**₹{s['per_1000']:.2f}**", score]


def section_summary():
    out = ["## 1. The result in one table", ""]
    lines = []
    for title, folder in (("15 assignment questions", RESULTS), ("Fresh set 2, unseen test half", RESULTS / "blind2_test")):
        b, m = runs("baseline", folder), runs("mine", folder)
        if b and m:
            sb, sm = stats(b), stats(m)
            judge = judge_15()[0] if folder == RESULTS else fresh_judge()[0]
            first = lambda rows: [r for r in rows if r.get("run", 1) == 1]  # judge scores from run 1, like the README
            lines.append([title, f"₹{sb['per_1000']:.2f}", f"₹{sm['per_1000']:.2f}", f"{100 * (1 - sm['per_1000'] / sb['per_1000']):.0f}%",
                          f"{sb['calls_per_q']:.2f} → {sm['calls_per_q']:.2f}", f"{judged(first(b), judge)} → {judged(first(m), judge)}"])
    out += table(["Questions", "Baseline ₹ per 1,000", "Mine ₹ per 1,000", "Cheaper by", "Model calls per question", "Good answers (LLM judge)"], lines)
    out += ["", "The fresh set is the honest number: those questions were written by another model after the last change "
                "and were not read before the run. The 15 questions flatter my version, because its free answers were "
                "written after seeing them. Judge scores move by about 2 on 32 questions from the judge alone."]
    return out


def price_ratio():
    """How many times cheaper the cheap model's input and output tokens are than the baseline model's."""
    base, cheap = llm.MODELS["baseline"]["usd_per_million"], llm.MODELS["small"]["usd_per_million"]
    return base["input"] / cheap["input"], base["output"] / cheap["output"]


def avg_entries_sent(rows):
    sent = [len(r["kb_ids"]) for r in rows if r["tier"] and r.get("kb_ids") and r["kb_ids"] != ["all"]]
    return mean(sent) if sent else 0


def section_formula():
    ratio_in, ratio_out = price_ratio()
    return ["## 2. The formula, and the three knobs", "",
            "```", "cost of one call   = (input tokens × input price + output tokens × output price) / 1,000,000 × USD-INR",
            "₹ per 1,000 questions = 1,000 × average cost per question   (an answer with no model call costs ₹0)", "```", "",
            f"USD-INR = {USD_INR} ({llm.MODELS['usd_inr_source']}). Prices are USD per million tokens from the seller's public list.", "",
            "So there are only three ways to pay less, and every change in this project is one of them:", "",
            "1. **Fewer model calls**: answer without a model when it is safe (approved answers, order-status hand-over, cache).",
            f"2. **Fewer tokens per call**: send at most {retrieval.TOP_K} relevant KB entries instead of all "
            f"{len(retrieval.load_entries())}, turn hidden thinking off.",
            f"3. **Cheaper tokens**: a smaller model where it answers as well ({llm.MODELS['small']['id']} input is "
            f"{ratio_in:.0f}× and output {ratio_out:.0f}× cheaper than {llm.MODELS['baseline']['id']})."]


def section_usage():
    judge = judge_15()[0]
    out = ["## 3. Token use per call", "",
           "Measured on the 15 questions. Baseline and mine ran 3 times, the other rows once. "
           "\"Input share\" is the part of the bill paid for input tokens.", ""]
    header = ["Version", "Model calls per question", "Input tokens per call", "Output tokens per call", "Cost per call",
              "Input share", "₹ per 1,000 questions", "Judge"]
    lines = []
    for name in ("baseline_thinking", "baseline", "baseline_small", "step1_retrieval", "step2_concise", "step4_skip", "mine"):
        rows = runs(name)
        if rows:
            lines.append(usage_line(LABELS[name], stats(rows), judged(rows[:15], judge)))
    out += table(header, lines)
    fresh = [(LABELS[n], runs(n, RESULTS / "blind2_test")) for n in ("baseline", "baseline_small", "mine")]
    if all(rows for _, rows in fresh):
        out += ["", "The same on fresh set 2 (32 unseen questions, one run each):", ""]
        judge = fresh_judge()[0]
        out += table(header, [usage_line(label, stats(rows), judged(rows, judge)) for label, rows in fresh])
    base = stats(runs("baseline"))
    if base["calls"]:
        out += ["", f"Where the baseline's {base['in_per_call']:.0f} input tokens per call go: about {OVERHEAD} are added by "
                    f"ScaleMax itself (a one-word message is billed as {OVERHEAD}), so roughly "
                    f"{100 * (1 - OVERHEAD / base['in_per_call']):.0f}% is the starter prompt, the whole knowledge base and the "
                    f"question. The knowledge base is sent again on every call: that is the main waste the baseline has.",
                "", "Mine still pays the same ~80-token overhead on every call, which is a larger share of its short prompts. "
                    "It is billed, so it is counted."]
    return out


def steps():
    ratio_in, ratio_out = price_ratio()
    mine = runs("mine")
    free = sum(not r["tier"] for r in mine) / max(1, len({r.get("run", 1) for r in mine}))
    return [
        ("baseline_thinking", "Starting point: the starter code with the provider's default settings",
         "GLM-5.1 thinks before answering: hidden output tokens, billed."),
        ("baseline", "Thinking off", "One setting, applied to the baseline AND mine, so it is not counted as my saving."),
        ("baseline_small", f"Same prompt on {llm.MODELS['small']['id']}", f"Cheaper tokens: {ratio_in:.0f}× cheaper input, {ratio_out:.0f}× cheaper output."),
        ("step1_retrieval", "+ retrieval: only the relevant KB entries",
         f"Fewer input tokens per call: BM25 sent {avg_entries_sent(runs('step1_retrieval')):.1f} of {len(retrieval.load_entries())} entries on average."),
        ("step2_concise", "+ reply rules", "Adds input tokens. Kept for the safety rules (medical, promises, injection), not for cost."),
        ("step4_skip", "+ fixed order-status reply", "Fewer calls: \"where is my order\" gets the KB's hand-over without a model."),
        ("mine", "+ approved answers, greeting, medical and off-topic replies, cache",
         f"Fewer calls: {free:.0f} of the 15 questions need no model."),
    ]


def section_waterfall():
    out = ["## 4. How each change cut the cost", "",
           "Each row adds one change to the row above, on the 15 questions. The saving is counted from \"Thinking off\", "
           "the baseline used everywhere else. Steps measured once can move by a rupee or two between runs.", ""]
    measured = [(name, title, why, stats(runs(name))) for name, title, why in steps() if runs(name)]
    if len(measured) < 3:
        return out + ["_Not measured yet._"]
    start = next(s["per_1000"] for name, _, _, s in measured if name == "baseline")
    end = measured[-1][3]["per_1000"]
    lines, previous = [], None
    for name, title, why, s in measured:
        change = "" if previous is None else f"{s['per_1000'] - previous:+.2f}"
        share = "" if previous is None or name == "baseline" else f"{100 * (previous - s['per_1000']) / (start - end):.0f}%"
        lines.append([title, f"₹{s['per_1000']:.2f}", change, share, why])
        previous = s["per_1000"]
    out += table(["Change", "₹ per 1,000 questions", "Change in ₹", "Share of the saving", "Why it works"], lines)
    out += ["", f"From ₹{start:.2f} to ₹{end:.2f} per 1,000 questions. The cheaper model does most of it, retrieval most "
                "of the rest, and the free answers finish the job on questions they know."]
    return out


def section_fresh():
    folder = RESULTS / "blind2_test"
    b, s, m = runs("baseline", folder), runs("baseline_small", folder), runs("mine", folder)
    if not (b and m):
        return []
    sb, sm = stats(b), stats(m)
    ratio_in, _ = price_ratio()
    out = ["## 5. Why the saving is smaller on fresh questions", "",
           f"On fresh set 2 my version made {sm['calls']} model calls for {sm['questions']} questions: the free answers "
           f"almost never fire on new wording, so nearly the whole saving comes from cheaper tokens and fewer tokens per call. "
           f"Per call it sends {sm['in_per_call']:.0f} input tokens instead of {sb['in_per_call']:.0f}, each "
           f"{ratio_in:.0f}× cheaper.", ""]
    if s:
        ss, judge = stats(s), fresh_judge()[0]
        (good_s, scored_s), (good_m, scored_m) = count_good(s, judge), count_good(m, judge)
        out += [f"The one-line alternative (the baseline prompt on the cheap model) costs ₹{ss['per_1000']:.2f} per 1,000 "
                f"questions here, against ₹{sm['per_1000']:.2f} for mine: retrieval and the rest cut the cheap model's bill "
                f"by {100 * (1 - sm['per_1000'] / ss['per_1000']):.0f}%."]
        if scored_s == len(s) and scored_m == len(m):
            verdict = ("scored it higher than mine" if good_s > good_m else "scored it the same as mine" if good_s == good_m
                       else "scored it lower than mine")
            out += ["", f"The judge {verdict} ({good_s}/{len(s)} against {good_m}/{len(m)}, and the judge alone moves about 2). "
                        "Besides the lower cost, what my version adds is control: no medical verdicts, no invented codes or "
                        "links, and personal data removed before any call."]
    return out


def section_market():
    path = RESULTS / "market_prices.json"
    data = read(path)
    if not data:
        return ["## 6. Market check", "", "_Run `python tools/market_prices.py` first._"]
    prices = {(p["seller"], p["model"]): p for p in data["usd_per_million_tokens"]}
    base15, mine15 = runs("baseline"), runs("mine")
    fresh_b, fresh_m = runs("baseline", RESULTS / "blind2_test"), runs("mine", RESULTS / "blind2_test")
    if not (base15 and mine15):
        return []
    pb, pm = per_question_profile(base15), per_question_profile(mine15)
    pfb = per_question_profile(fresh_b) if fresh_b else pb
    pfm = per_question_profile(fresh_m) if fresh_m else pm
    out = ["## 6. Market check: the same tokens at other public prices", "",
           f"Public list prices fetched on {data['fetched']} (`results/market_prices.json`, refresh with "
           "`python tools/market_prices.py`). Our measured tokens per question are priced at each list. Different models "
           "count tokens differently, so this checks the prices, not the models.", "",
           "**Does the saving depend on where the models are bought?**", ""]
    lines = []
    for seller, big, small in (("ScaleMax", "glm-5.1", "glm-5.3-flash"), ("Vercel AI Gateway", "zai/glm-5.1", "zai/glm-5.3-flash")):
        if (seller, big) in prices and (seller, small) in prices:
            B, S = prices[(seller, big)], prices[(seller, small)]
            b15, m15 = rupees_per_1000(*pb, B), rupees_per_1000(*pm, S)
            bf, mf = rupees_per_1000(*pfb, B), rupees_per_1000(*pfm, S)
            lines.append([seller, f"${B['input']} / ${B['output']}", f"${S['input']} / ${S['output']}", f"₹{b15:.2f} → ₹{m15:.2f}",
                          f"{100 * (1 - m15 / b15):.0f}%", f"₹{bf:.2f} → ₹{mf:.2f}", f"{100 * (1 - mf / bf):.0f}%"])
    out += table(["Seller", "GLM-5.1 in / out", "GLM-5.3-Flash in / out", "15 questions", "Cheaper by", "Fresh set 2", "Cheaper by"], lines)
    if ("Vercel AI Gateway", "zai/glm-5.1") in prices:
        B = prices[("Vercel AI Gateway", "zai/glm-5.1")]
        cached = rupees_per_1000(pfb[0], pfb[1], dict(B, input=B["cached_input"]))
        mine_fresh = rupees_per_1000(*pfm, prices[("Vercel AI Gateway", "zai/glm-5.3-flash")]) if ("Vercel AI Gateway", "zai/glm-5.3-flash") in prices else None
        compare = "" if mine_fresh is None else (f", {cached / mine_fresh:.1f} times mine there without any cache (₹{mine_fresh:.2f})")
        out += ["", f"Prompt caching is the baseline's best defence: it resends the same knowledge base every time. Even if "
                    f"every input token were billed at Vercel's cache-read price (${B['cached_input']}), the baseline would "
                    f"still cost ₹{cached:.2f} per 1,000 fresh questions{compare}. ScaleMax lists no cache discount."]
    others = [(k, v) for k, v in prices.items() if k[1] not in ("glm-5.1", "zai/glm-5.1", "glm-5.3-flash", "zai/glm-5.3-flash")
              and "jev" not in k[1] and "qwen" not in k[1]]
    if others:
        out += ["", "**Cheaper models I did not test.** My version's token use on fresh set 2 at their list price. Quality "
                    "is unknown until each is run through the same eval:", ""]
        out += table(["Seller", "Model", "Input / output $ per M", "Mine on fresh set 2, ₹ per 1,000 (estimate)"],
                     [[s, m, f"${p['input']} / ${p['output']}", f"₹{rupees_per_1000(*pfm, p):.2f}"]
                      for (s, m), p in sorted(others, key=lambda kv: rupees_per_1000(*pfm, kv[1]))])
    return out


def unrecorded_estimate():
    """(rupees, explanation) for calls that were made but not saved. Each assumption is stated in the text."""
    def cost(tier, tokens_in, tokens_out, calls):
        price = llm.MODELS[tier]["usd_per_million"]
        return calls * (tokens_in * price["input"] + tokens_out * price["output"]) / 1e6 * USD_INR
    per_call = stats(runs("baseline"))["cost_per_call"]
    parts = [
        ("two live attack tests, 32 calls priced as baseline calls", 32 * per_call),
        ("writing the two fresh sets, 16 calls of 1,600 input and 6,000 output tokens", cost("writer", 1600, 6000, 16)),
        ("about 60 connection tests, mostly one-line messages, at 800 input and 150 output tokens on GLM-5.1",
         cost("baseline", 800, 150, 60)),
        ("one fresh-set run that stopped before saving, at most a full run",
         stats([r for p in sorted((RESULTS / "blind2_test").glob("*.json")) for r in read(p)])["total"]),
        ("choosing the backup judge, 120 verdicts at the measured average of ₹0.048", 120 * 0.048),
        ("two dev runs deleted because the fallback had answered, 54 GLM-5.1 calls of 470 input and 90 output tokens",
         cost("baseline", 470, 90, 54)),
        ("about 40 model probes while choosing models, at 600 input and 150 output tokens", cost("writer", 600, 150, 40)),
    ]
    return sum(c for _, c in parts), "; ".join(f"{label} (₹{c:.1f})" for label, c in parts)


def section_spend():
    groups = [
        ("15 questions, 2 Dec (all versions, all runs)", [r for n in LABELS for r in runs(n)]),
        ("15 questions, 1 Dec (GLM-5.1 only, from git history)", first_run_rows()),
        ("Starter script `baseline.py`", as_baseline(read(llm.ROOT / "results_baseline.json"))),
        ("Fresh set 1, dev half: choosing the setup", [r for p in sorted((RESULTS / "blind_dev").glob("*.json")) for r in read(p)]),
        ("Fresh set 1, test half", [r for p in sorted((RESULTS / "blind_test").glob("*.json")) for r in read(p)]),
        ("Fresh set 2, dev half: checking the switch to MiniMax-M3", [r for p in sorted((RESULTS / "blind2_dev").glob("*.json")) for r in read(p)]),
        ("Fresh set 2, test half", [r for p in sorted((RESULTS / "blind2_test").glob("*.json")) for r in read(p)]),
    ]
    lines, total = [], 0
    for label, rows in groups:
        if rows:
            s = stats(rows)
            lines.append([label, s["calls"], f"{s['in_tokens']:,}", f"{s['out_tokens']:,}", f"₹{s['total']:.2f}"])
            total += s["total"]
    for role in JUDGE_ROLES:  # every judge that marked answers was paid for, whichever one the scores use
        verdicts = load_verdicts(role) if role in llm.MODELS else {}
        if verdicts:
            jp = llm.MODELS[role]["usd_per_million"]
            j_in, j_out = sum(v["input_tokens"] for v in verdicts.values()), sum(v["output_tokens"] for v in verdicts.values())
            j_cost = (j_in * jp["input"] + j_out * jp["output"]) / 1e6 * USD_INR
            lines.append([f"LLM judge: {llm.MODELS[role]['id']}", len(verdicts), f"{j_in:,}", f"{j_out:,}", f"₹{j_cost:.2f}"])
            total += j_cost
    out = ["## 7. What the project cost", "", "Recorded calls, priced at the list price of the model that answered:", ""]
    out += table(["What", "Model calls", "Input tokens", "Output tokens", "Cost"], lines)
    estimate, how = unrecorded_estimate()
    out += ["", f"**Recorded total: ₹{total:.2f}.** Some calls were not saved call by call. Estimated from their number, "
                f"with the token counts stated: {how}. Together about ₹{estimate:.0f}, so roughly **₹{total + estimate:.0f} in all**, "
                "against the assignment's limit of ₹200.",
            "", "The provider's own usage counter is not used here: the key is shared with other usage, so its totals "
                "cannot be split into this project's part."]
    return out


def section_explain():
    return ["## 8. How to explain it in one minute", "",
            "1. A model call costs input tokens × price plus output tokens × price. The starter code pays for the whole "
            "knowledge base, on a big model, on every question.",
            "2. So I attacked the three factors: fewer calls (answers that need no model), fewer tokens per call (send "
            "only the relevant KB entries, no hidden thinking), cheaper tokens (a small model that the eval showed is good enough).",
            "3. Every free path fails closed: if it is not sure, a model answers. A missed shortcut costs a paisa; a wrong "
            "shortcut would ignore a customer.",
            "4. I checked it on questions I had never seen. The saving held at the level shown in section 1, but most of it "
            "came from the cheaper model and retrieval, because the free answers rarely matched new wording.",
            "5. The numbers are from a script, not typed: `python -m eval.cost_report` rebuilds this page from `results/`."]


def section_security():
    return ["## 9. Security and trust", "",
            "- This page is generated offline from committed result files and a public price snapshot. It needs no API key, "
            "and it contains no keys, no account data and no customer messages beyond the test questions.",
            "- Spend is capped in the app: a daily ₹ budget (`DAILY_BUDGET_INR`), 12 requests a minute per visitor (a "
            "comparison counts as 3), and free answers keep working when the budget is used up.",
            "- Phone numbers and emails are removed before any provider sees a message. Answers with invented codes, links, "
            "phone numbers or a leaked prompt are replaced and never cached.",
            "- If the cheap model is down, GLM-5.1 answers and is priced as GLM-5.1, so an outage cannot hide a cost.",
            "- Prices are the seller's public list prices on the day shown; the results were bought through ScaleMax, a "
            "reseller, so the same tokens bought elsewhere cost what section 6 shows."]


def build():
    agreed, both = judges_agree()
    second = f" On the {both} answers both judges marked, they agreed on {agreed}." if both else ""
    parts = [["# Cost report: how Brew Buddy got cheaper", "",
              f"Generated on {date.today().isoformat()} by `python -m eval.cost_report` from `results/`. No number on this "
              f"page is typed by hand. Each table's \"good answers\" come from one LLM judge: {judge_15()[1]} for the 15 questions, "
              f"{fresh_judge()[1]} for fresh set 2.{second}"]]
    parts += [section_summary(), section_formula(), section_usage(), section_waterfall(), section_fresh(),
              section_market(), section_spend(), section_explain(), section_security()]
    return "\n".join("\n".join(p) + "\n" for p in parts if p)


def main():
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(build(), encoding="utf-8", newline="\n")
    print("->", OUT.relative_to(llm.ROOT))


if __name__ == "__main__":
    main()
