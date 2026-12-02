"""Saves today's public list prices for the models we compare to results/market_prices.json.

    python tools/market_prices.py

Both lists are public and need no key, so anyone can re-check the numbers in docs/COST_REPORT.md:
- https://api.scalemax.pro/token/v1/models   (the reseller our results were bought through)
- https://ai-gateway.vercel.sh/v1/models      (Vercel's AI Gateway: provider list prices, no markup)
"""
import json
import sys
from datetime import date
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
SCALEMAX = "https://api.scalemax.pro/token/v1/models"
GATEWAY = "https://ai-gateway.vercel.sh/v1/models"
WANTED_SCALEMAX = ["glm-5.1", "glm-5.3-flash", "qwen-3.8-27b", "gpt-6-luna", "deepseek-v4.1-flash", "minimax-m3"]
WANTED_GATEWAY = ["zai/glm-5.1", "zai/glm-5.3-flash", "zai/glm-4.7-flashx", "openai/gpt-oss-120b", "openai/gpt-oss-20b",
                  "google/gemini-3.8-flash", "anthropic/claude-haiku-5.5", "deepseek/deepseek-v4.1-flash", "typesafe-ai/jev-1.14.0"]


def per_million(value):
    return round(float(value) * 1_000_000, 6) if value is not None else None


def scalemax():
    rows = {m["id"]: m for m in requests.get(SCALEMAX, timeout=30).json()["data"]}
    return [{"seller": "ScaleMax", "model": i, "input": rows[i]["pricing"]["input_per_million"],
             "cached_input": rows[i]["pricing"]["input_per_million"], "output": rows[i]["pricing"]["output_per_million"]}
            for i in WANTED_SCALEMAX if i in rows]


def gateway():
    rows = {m["id"]: m for m in requests.get(GATEWAY, timeout=30).json()["data"]}
    out = []
    for i in WANTED_GATEWAY:
        if i in rows:
            p = rows[i]["pricing"]
            out.append({"seller": "Vercel AI Gateway", "model": i, "input": per_million(p.get("input")),
                        "cached_input": per_million(p.get("input_cache_read") or p.get("input")), "output": per_million(p.get("output"))})
    return out


def main():
    prices = scalemax() + gateway()
    if not prices:
        sys.exit("no prices fetched")
    data = {"fetched": date.today().isoformat(), "sources": [SCALEMAX, GATEWAY], "usd_per_million_tokens": prices}
    path = ROOT / "results" / "market_prices.json"
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(len(prices), "prices ->", path.relative_to(ROOT))


if __name__ == "__main__":
    main()
