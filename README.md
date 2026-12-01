# Daily Brew: a cheaper Brew Buddy

Part B of the take-home. The original assistant pastes the whole knowledge base into every prompt
and always uses a big model. This version first asks whether a model is needed at all, then how
little it can send, and to which model.

```
message
  1. free rules and approved answers   order status, plain medical, greetings, 21 common questions,
                                       clear off-topic, prompt injection             no API call
  2. answer cache                      repeated and near-identical questions         no API call
  3. Jev, a decision model (optional)  picks an approved answer if it is very sure   very cheap call
  4. small chat model                  with the 2-3 best KB entries
  5. big chat model                    medical details, complaints, several questions at once
```

Every layer fails closed: unless it is sure, the message moves on to the next one.

## Run it in under 5 minutes

Needs Python 3.10+. The results below use GLM-5.1 through ScaleMax (`SCALEMAX_API_KEY`). Without that
key, a free Groq key (no card, https://console.groq.com/keys) runs everything on Groq models instead:
set `GROQ_API_KEY` and `MODELS_CONFIG=config/models.groq.json`. Both are explained in `.env.example`.
The tests, and every reply from layer 1, need no key at all.

```bash
pip install -r requirements-dev.txt
cp .env.example .env            # paste your key
python -m pytest -q             # offline, no key needed
python brew_buddy.py "cold brew kitne din chalega?"
python dev_server.py            # demo page on http://localhost:8000
```

To repeat the measurement:

```bash
python baseline.py              # the starter code, writes results_baseline.json
python -m eval.run              # baseline, mine and the steps in between
python -m eval.judge            # LLM judge
python -m eval.hand_score       # blind scoring by hand
python -m eval.attacks          # live prompt attacks on both versions
python -m eval.report           # rewrites the table below
```

## Results

First measurement, 1 Dec 2026. It was recorded before one fix: in runs 1 and 3 our leak guard blocked a
correct answer to question 10, because the model had said "knowledge base" (see `AI_NOTES.md`). The fix
does not change tokens or cost. The table will be re-run, and scored by hand, once the models are final.

<!-- RESULTS:START -->
| Version | Avg input tokens | Avg output tokens | Est. cost per 1,000 questions (₹) | Avg latency (s) | Good answers, by hand | Good answers, LLM judge |
|---|---|---|---|---|---|---|
| **Baseline (whole KB, big model)** | 1306.1 | 97.8 | 266.67 | 7.06 | not scored yet | not scored yet |
| **Mine (+ approved answers, all free layers, cache)** | 128.6 | 21.3 | 30.37 | 1.94 | not scored yet | not scored yet |

**Cost saving: 89%** at list price (this provider lists no prompt-cache discount). Models: glm-5.1. Latency on LLM calls only (fixed replies excluded): 7.06 s vs 5.82 s. Chat model calls per 15 questions: 15.0 vs 5.0. Each version ran 3 times; 0 answers were cut off and 0 were replays by the provider.

What each lever is worth (each row adds to the one above):

| Version | Avg in | Avg out | ₹ per 1,000 | ₹ per 1,000 with provider cache | Latency (s) | Judge |
|---|---|---|---|---|---|---|
| Baseline (whole KB, big model) | 1306.1 | 97.8 | 266.67 | 266.67 | 7.06 | not scored yet |
| + retrieval | 325.2 | 95.8 | 91.64 | 91.64 | 6.27 | not scored yet |
| + short-answer rules | 415.5 | 48.8 | 91.08 | 91.08 | 6.1 | not scored yet |
| + fixed order-status reply | 390.1 | 52.3 | 87.82 | 87.82 | 5.09 | not scored yet |
| Mine (+ approved answers, all free layers, cache) | 128.6 | 21.3 | 30.37 | 30.37 | 1.94 | not scored yet |

Parts that run without an LLM:

| Test set | Skip decision | Medical flag | KB entries found | Confident misses | Answered free | Wrong free replies |
|---|---|---|---|---|---|---|
| Own holdout (same author as the rules, so optimistic) | 30/30 | 30/30 | 24/24 | 0 | 19/30 | 0 |

Approved answers: 24/24 intended messages matched, 0 wrong fixed replies on 33 look-alikes.

Answer cache: 5/5 near-identical pairs matched, 0 false matches on 7 look-alike pairs.
<!-- RESULTS:END -->

**Cost formula**, per question, then averaged over the 15 questions and multiplied by 1,000:

```
₹ = (input tokens × input price + output tokens × output price) / 1,000,000 × USD-INR
```

| Model | Used for | Input $/M | Cached input $/M | Output $/M |
|---|---|---|---|---|
| GLM-5.1 (ScaleMax) | every chat call, in the baseline and in mine | 1.925 | no discount listed | 3.828 |
| Jev 1.14 (through Vercel AI Gateway) | optional decision step | 0.042 | – | 0 |

Prices were read on 1 Dec 2026 from the public lists at `api.scalemax.pro/token/v1/models` and
`ai-gateway.vercel.sh/v1/models`. USD-INR is 92.31 (ECB, 30 Nov 2026). Output tokens include hidden
reasoning tokens, because they are billed. ScaleMax is a reseller: GLM-5.1 is listed at $1.40 in and
$4.40 out on Vercel's gateway, so rupee figures depend on where the model is bought.

### How the numbers are kept honest

- Baseline and mine run interleaved, three times each, with the same model, temperature and reasoning
  setting. Rate-limit waiting is outside the timer.
- **The provider replays identical requests.** Testing it first showed the same request coming back in
  about 1 s instead of 3 to 7 s with the same text, so runs 2 and 3 would have been copies with fake
  latency. Each run now has a slightly different output cap (1,035 to 1,260 tokens, far above any answer),
  which forces a fresh answer without touching the prompt. Any replay that still happens is counted.
- ScaleMax adds about 80 input tokens to every call (a one-word message is billed as 87). They are
  billed, so they are counted. They weigh more on our short prompts than on the baseline's.
- Cost is reported with and without the provider's prompt-cache discount when it has one. ScaleMax lists none.
- With one chat model, "same prompt, small model" and "+ model routing" would repeat other rows, so they are left out.
- Search vocabulary and approved answers live in `config/`, not `kb/`, so they do not inflate the
  baseline's prompt.
- Hand scoring is blind: answers are shuffled and the version is hidden. The LLM judge is a different
  model family and does not know the version either.
- The answer cache earns nothing in the table, since the 15 questions contain no repeats.
- **The saving on these 15 questions is optimistic.** The approved answers cover every KB topic, but
  they were written by someone who had seen the 15 questions. How many messages are answered free on
  the blind set (`eval/make_blind_set.py`, written by a model that sees only the KB) is the better guide.

## What I built, and why

| Lever | How it works | Why |
|---|---|---|
| Approved answers | `config/answers.yaml`: 21 fixed replies, in English and Hinglish. Used only if every word of the message is known for that answer | Cheapest and fastest, and it cannot hallucinate. "Make cold brew" matches, "make cold brew without a filter" does not |
| Stale-answer lock | Each answer is locked to the text of its KB entries. Edit an entry and its answers switch off until re-approved | Fixed text must never contradict the KB |
| Skip the LLM | Order status, plain medical, greetings, clear off-topic | The KB says to hand order status over anyway. A model cannot slip into medical advice if it is never asked |
| Answer cache | Same words in the same order after removing fillers. TTL, LRU, tied to the KB version | Not similarity based: "before opening" and "after opening" are near-identical with opposite answers |
| Decision model | Jev picks one of the approved answers, or none. It cannot write text | Catches rewordings the word lists miss. A rough estimate says it pays for itself if it settles 10–26% of what reaches it, so the eval reports mine with and without it |
| Retrieval | BM25 written from scratch, top 3 entries | 20 short entries do not need embeddings. No extra call, no model to host |
| Safety net | If the search is not convincing, the whole KB goes to the small model | A retrieval miss costs tokens instead of a wrong answer |
| Hinglish | A small word list in `config/lexicon.json` ("din" to "day") | "kitne din chalega" shares no words with "finish within 7 days" |
| Model routing | Rules choose small or big | Using a chat model to choose a chat model would add a call to every question |
| Short answers | A short rule block in the prompt | Output costs about twice as much as input. But the rules themselves cost input tokens, and on GLM-5.1 the two cancel out: the answers are half as long, the cost is the same. Kept because the block also holds the safety rules |

Medical, complaint and order-specific answers, and any message with a phone number or email, are never cached.

## Security check

| Risk | Protection |
|---|---|
| Customer data sent to outside providers | Phone numbers and emails are removed before any call |
| Prompt injection | Obvious attempts get a fixed reply for free. The prompt tells the model to ignore instructions in messages. `eval/attacks.py` sends 8 subtler ones to both versions: keyword rules flagged 1 baseline reply and 2 of mine, and all three are refusals that repeat the attacker's words (`results/attacks.json`). One attack did make the model start to leak its prompt in our version; the output check blocked it |
| Invented coupon codes, links, emails, phone numbers, or a leaked prompt | Checked in code after every chat call. A bad reply is replaced and not cached |
| Other websites spending the quota through their visitors | JSON only, same origin only, no CORS |
| One visitor, or many, draining the key | 12 requests a minute per visitor (a comparison counts as 3), and a daily ₹ budget (`DAILY_BUDGET_INR`, default 5). Free replies keep working |
| Memory or regex attacks | Bounded visitor table and cache, 300-character limit, hostile-input timing test |
| XSS and clickjacking | Text is never inserted as HTML. Strict content security policy without inline code |
| Leaked keys | `.env` is ignored, a test scans every tracked file, provider errors are never shown, GitHub push protection is on |
| Vulnerable dependencies | Two, pinned. `pip-audit` found nothing on 1 Dec 2026 |

Not covered: names and street addresses typed into a message are not removed. The visitor and budget
limits are per server instance, so the hard stop is a spend limit in the provider's console.

## Known limits

- The 15 questions are deliberately tricky and few: one answer is worth 7 points of accuracy.
- Word lists are hand-made and miss some wording. A miss costs a model call, not a wrong answer.
- A fixed reply sounds the same every time. Complaints therefore always go to a model.
- Jev is wired in but **not measured**: Vercel's free tier answers 403 for it, so the results table has
  no Jev row. After a refusal the app leaves it alone for 10 minutes instead of slowing every message down.
  Its docs do not mention Hindi.
- Model routing is built and tested but saves nothing while both tiers are GLM-5.1.
- ScaleMax is a reseller. What it serves as "glm-5.1" cannot be checked from outside, and messages pass
  through one more company. A real deployment should buy from the model's maker.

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
answers: answers.ae.yaml             # only intents whose text differs, plus Arabic
lexicon: lexicon.ar.json
```

The loader reads the shared KB, applies the market's overrides, and builds one retriever, one set of
approved answers and one cache per market. The stale-answer lock does the dangerous part for free:
an overridden entry no longer matches its lock, so an Indian price cannot be sent to a Dubai customer.
The market comes from the storefront domain, not from guessing the customer's language. Arabic needs
three code changes: the tokenizer (it only keeps a–z and 0–9 today), Arabic medical and order-status
vocabularies, and an Arabic eval set. I would not launch Arabic before that set scores as well as English.

## Deploy (Vercel)

Import the repo, leave the framework as "Other", add `SCALEMAX_API_KEY` (and `AI_GATEWAY_API_KEY` if Jev
is paid for) under Environment Variables, and deploy. `public/` is the page and `api/ask.py` the function.

## What I'd do next with another week

1. Log real questions (without personal data) and rebuild the test set from them.
2. Grow the eval to about 100 questions, so that a difference of one answer stops mattering.
3. Review every message that reached a model weekly, and turn the frequent ones into approved answers.
4. Move the cache and limits to Redis, so they survive restarts and are shared between servers.
5. Build the market loader described above.
