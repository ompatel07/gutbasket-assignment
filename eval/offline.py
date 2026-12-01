"""Checks router, retrieval and cache with NO API calls. Usage: python -m eval.offline"""
import yaml

from brew_buddy import HEALTH_ENTRY, RETRIEVER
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
    print("cache:", *check_cache())
