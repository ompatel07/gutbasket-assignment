# Daily Brew: a cheaper Brew Buddy

Part B of the take-home. The original assistant pastes the whole knowledge base into every prompt
and always uses a big model. This version decides first how little it can send, and to which model.

## Run it in under 5 minutes

Needs Python 3.10+ and a free Groq key (no card) from https://console.groq.com/keys

```bash
pip install -r requirements-dev.txt
cp .env.example .env            # paste your key after GROQ_API_KEY=
python -m pytest -q             # offline, no key needed
python brew_buddy.py "cold brew kitne din chalega?"
python dev_server.py            # demo page on http://localhost:8000
```

To repeat the measurement (about 20 minutes, because of free-tier rate limits):

```bash
python baseline.py              # the starter code, writes results_baseline.json
python -m eval.run              # baseline, mine and the steps in between
python -m eval.judge            # LLM judge
python -m eval.hand_score       # blind scoring by hand
python -m eval.report           # rewrites the table below
```

## Results

<!-- RESULTS:START -->
_Not measured yet._
<!-- RESULTS:END -->

**Cost formula**, per question, then averaged over the 15 questions and multiplied by 1,000:

```
₹ = (input tokens × input price + output tokens × output price) / 1,000,000 × USD-INR
```

| Model (Groq) | Used for | Input $/M | Cached input $/M | Output $/M |
|---|---|---|---|---|
| gpt-oss-120b | baseline, and the hard questions in mine | 0.33 | 0.17 | 0.71 |
| gpt-oss-20b | simple questions in mine | 0.17 | 0.09 | 0.36 |

Prices were read from Groq's docs on 1 Dec 2026. USD-INR is 92.31 (ECB, 30 Nov 2026). Output tokens
include the model's hidden reasoning tokens, because they are billed.

### How the numbers are kept honest

- Baseline and mine run interleaved, three times each, with the same temperature, token cap and
  reasoning setting. Rate-limit waiting is outside the timer.
- Groq discounts repeated prompt prefixes by 50%. The baseline sends the same prefix every time, so
  ignoring this would overstate the saving. Cost is reported both with and without the discount.
- A "same prompt, small model" row is included, because a one-line change is the real competitor.
- Search vocabulary lives in `config/`, not `kb/`, so it does not inflate the baseline's prompt.
- Hand scoring is blind: answers are shuffled and the version is hidden. The LLM judge is a different
  model family and does not know the version either.
- The answer cache earns nothing in the table, since the 15 questions contain no repeats. It is
  tested separately on look-alike pairs.

## What I built, and why

| Lever | How it works | Why |
|---|---|---|
| Retrieval | BM25 written from scratch in `buddy/retrieval.py`, top 3 entries | 20 short entries do not need embeddings. No extra API call, no model to host, easy to explain |
| Safety net | If the search is not confident, the whole KB goes to the small model | A retrieval miss costs tokens instead of a wrong answer |
| Hinglish | A small word list in `config/lexicon.json` ("din" to "day") | "kitne din chalega" shares no words with "finish within 7 days" |
| Model routing | Rules, not an LLM. Medical, complaints and multi-part questions go to the big model | Using an LLM to choose an LLM would add a call to every question |
| Skip the LLM | A pure order-status message gets a fixed hand-over reply, in English or Hinglish | The KB says to hand these over anyway. Only used if every word is order-status vocabulary |
| Answer cache | Same words in the same order after removing fillers. TTL, LRU, tied to the KB version | Not similarity based: "before opening" and "after opening" are near-identical with opposite answers |
| Short answers | Three-sentence limit and rules for health, complaints and order promises | Output costs about twice as much as input |

Medical, complaint and order-specific answers are never cached. Medical questions always carry the
health-safety entry.

## Known limits

- The 15 questions are deliberately tricky, so real traffic probably has more easy questions.
- Fifteen questions is a small sample: one answer is worth 7 points of accuracy.
- Routing rules and the Hinglish list are hand-made and will miss some wording. Misses go to the LLM.
- On Vercel the answer cache and visitor limit live in memory, per server instance.

## Bonus: launching in Dubai

Keep one codebase and one shared KB, and move what differs into a file per market:

```yaml
# config/markets/ae.yaml
currency: AED
languages: [en, ar]
kb_overrides:            # same ids, only the entries that differ
  kb-004: {text: "Orders ship in ... Delivery takes ... within the UAE."}
  kb-012: {text: "Current prices are ... AED"}
disabled_entries: [kb-015, kb-020]   # e.g. BREW15, UPI and COD rules
templates: {order_status: {en: "...", ar: "..."}}
lexicon: lexicon.ar.json
```

The loader reads the shared KB, applies the market's overrides, and builds one retriever and one
cache per market, with the market in the cache key so an Indian price can never reach a Dubai
customer. The market comes from the storefront domain, not from guessing the customer's language.
Brewing, caffeine and storage entries stay shared. Three code changes are needed for Arabic: the
tokenizer (it only keeps a–z and 0–9 today), an Arabic medical and order-status vocabulary, and an
Arabic eval set. I would not launch Arabic before that eval set scores as well as English.

## Deploy (Vercel)

Import the repo, leave the framework as "Other", add `GROQ_API_KEY` under Environment Variables, and
deploy. `public/` is the page and `api/ask.py` the function. Requests are limited to 300 characters
and 12 per minute per visitor.

## What I'd do next with another week

1. Log real questions (without personal data), and rebuild the test set from them.
2. Grow the eval to about 100 questions so that a difference of one answer stops mattering.
3. Review every low-confidence question weekly and add the missing KB entries.
4. Move the cache to Redis, so that it survives restarts and is shared between servers.
5. Build the market loader described above.
