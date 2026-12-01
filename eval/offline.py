"""Checks router, retrieval and cache with NO API calls. Usage: python -m eval.offline"""
import yaml

from brew_buddy import APPROVED, HEALTH_ENTRY, RETRIEVER, plan
from buddy import router
from buddy.cache import cache_key


def check_routing(path="eval/holdout.yaml"):
    rows = yaml.safe_load(open(path, encoding="utf-8"))
    skip_ok = medical_ok = found = needed = confident_misses = 0
    failures = []
    for row in rows:
        route = router.classify(row["q"])
        entries, confident = RETRIEVER.search(row["q"], pin=[HEALTH_ENTRY] if route.medical else [])
        got = [e["id"] for e in entries]
        skipped = route.kind == "order_status"
        skip_ok += skipped == row["skip"]
        medical_ok += route.medical == row["medical"]
        missing = [i for i in row["needs"] if i not in got]
        needed += len(row["needs"])
        found += len(row["needs"]) - len(missing)
        # A miss while NOT confident is harmless (whole KB is sent). A confident miss is the real risk.
        confident_misses += bool(missing and (confident or route.medical))
        if skipped != row["skip"] or route.medical != row["medical"] or missing:
            failures.append((row["q"], f"skip={skipped} medical={route.medical} got={got} "
                                       f"missing={missing} confident={confident}"))
    return {"questions": len(rows), "skip_correct": skip_ok, "medical_correct": medical_ok,
            "entries_found": f"{found}/{needed}", "confident_misses": confident_misses}, failures


def check_free(path="eval/holdout.yaml"):
    """How many messages get a reply with no API call, and is that reply about the right thing?"""
    rows = yaml.safe_load(open(path, encoding="utf-8"))
    free, wrong = 0, []
    for row in rows:
        p = plan(row["q"])
        if not p.text:
            continue
        free += 1
        right = {
            "order status only": row["skip"],
            "approved answer": bool(row["needs"]) and set(row["needs"]) <= set(p.kb_ids) or p.intent == "human",
            "medical": row["medical"] and set(row["needs"]) <= {"kb-003", "kb-005"},
        }.get(p.reason, not row["needs"] and not row["skip"] and not row["medical"])
        if not right:
            wrong.append((row["q"], p.reason, p.intent, row["needs"]))
    return {"free": free, "wrong": len(wrong), "of": len(rows)}, wrong


def check_approved(path="eval/approved_cases.yaml"):
    cases = yaml.safe_load(open(path, encoding="utf-8"))
    matched = sum((APPROVED.match(q) or {}).get("id") == want for q, want in cases["match"])
    wrong = [q for q in cases["must_reach_chat"] if APPROVED.match(q)]
    return {"matched": f"{matched}/{len(cases['match'])}", "wrong": len(wrong), "of": len(cases["must_reach_chat"])}, wrong


def check_cache(path="eval/cache_pairs.yaml"):
    pairs = yaml.safe_load(open(path, encoding="utf-8"))
    hits = [cache_key(a) == cache_key(b) for a, b in pairs["should_hit"]]
    wrong = [(a, b) for a, b in pairs["must_not_hit"] if cache_key(a) == cache_key(b)]
    return {"hits": f"{sum(hits)}/{len(hits)}", "false_hits": len(wrong), "of": len(pairs["must_not_hit"])}, wrong


if __name__ == "__main__":
    summary, failures = check_routing()
    print("holdout:", summary)
    for question, detail in failures:
        print("  FAIL", question, "|", detail)
    print("free replies:", *check_free())
    print("approved answers:", *check_approved())
    print("cache:", *check_cache())
