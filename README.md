# Daily Brew: a cheaper Brew Buddy

> **Also in this repo:** [`shopify/`](shopify/), Task 2 as asked: the cart drawer of a real Shopify store
> with 25 Buy X Get Y offers, free items added by themselves, cart suggestions and coupon codes.
> [`cart/`](cart/) is an earlier, stand-alone cart and checkout for SKUs, packages and coupon codes,
> tested with 1 lakh SKUs and thousands of orders at once.

Part B of the take-home. The original assistant pastes the whole knowledge base into every prompt
and always uses a big model. This version first asks whether a model is needed at all, then how
little it can send, and to which model.

```
message
  1. free rules and approved answers   order status, plain medical, greetings, 21 common questions,
                                       clear off-topic, prompt injection             no API call
  2. answer cache                      repeated and near-identical questions         no API call
  3. Jev, a decision model (optional)  picks an approved answer if it is very sure   very cheap call
  4. cheap chat model                  GLM-5.3-Flash with the 2-3 best KB entries,   about 10x cheaper
                                       answers of at most 50 words                   per token than GLM-5.1
     if it is down                     MiniMax-M3 (same price), then GLM-5.1
```

Every layer fails closed: unless it is sure, the message moves on to the next one. Medical messages,
complaints and messages with several questions still get their own route (health or returns entry
pinned, never cached), but on fresh questions a bigger model did not answer them better, so they use the
same model. **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** explains the design, its decisions and its
failure handling.

## Run it in under 5 minutes

Needs Python 3.10+. The results below use models bought through ScaleMax (`SCALEMAX_API_KEY`): GLM-5.1
for the baseline, GLM-5.3-Flash for mine (MiniMax-M3 as its same-price spare), and Qwen 3.8 27B or Kimi-K3
as the judge. Without that key, a free Groq
key (no card, https://console.groq.com/keys) runs everything on Groq models instead:
set `GROQ_API_KEY` and `MODELS_CONFIG=config/models.groq.json`. Both are explained in `.env.example`.
The tests, and every reply from layer 1, need no key at all.

```bash
pip install -r requirements-dev.txt
cp .env.example .env            # paste your key
python -m pytest -q             # offline, no key needed
python brew_buddy.py "cold brew kitne din chalega?"
python dev_server.py            # chat page on http://localhost:8000
```

The chat page is for checking answers by hand. Every reply shows its path (free or which model), tokens,
cost and time, the exact KB entries the model was given, and what the provider saw after phone numbers
and emails were removed. Mark each reply Good or Bad with a note; the checks stay in your browser and can
be downloaded as JSON. "Compare with the original" puts the baseline's answer next to it, and "Random
test question" picks one of the 15 questions or a dev-half question and shows what a good answer needs.
**Contextual memory.** The page keeps the last two exchanges and sends them with the next message, so a
follow-up such as "and the hazelnut one?" or "uska price?" is understood. The server stores nothing (no
database, nothing to leak, and it suits a serverless host). Memory is used only when a short message points
back ("it", "that one", "what about", "aur"): the search and the medical/complaint check then use the last
question too, and the answer is never cached. Free replies still decide on the new message alone. The
history comes from the browser, so it is treated as untrusted: cut short, personal data removed, injection
dropped, given to the model as quoted reference, and ignored by the output check (a coupon code that
appears only in a forged history is still blocked). "New chat" clears it. The measured pipeline sends no
history, so memory does not change any result in the tables.

Comparisons cost about ₹0.30 each, so for a longer session raise the daily cap in `.env`, for example
`DAILY_BUDGET_INR=30`.

To repeat the measurement:

```bash
python baseline.py              # the starter code, writes results_baseline.json
python -m eval.run              # baseline, mine and the steps in between, on the 15 questions
python -m eval.make_blind_set   # fresh questions from another model, split into dev and test
python -m eval.run --blind test --only baseline mine baseline_small
python -m eval.judge            # LLM judge
python -m eval.hand_score       # blind scoring by hand
python -m eval.attacks          # live prompt attacks on both versions
python -m eval.report           # rewrites the table below
python tools/market_prices.py   # snapshot of today's public prices (no key)
python -m eval.cost_report      # docs/COST_REPORT.md: tokens per call, total spend, where the saving came from
```

## Results

Measured on 2 Dec 2026, in one session, on two sets of questions:

1. **The assignment's 15 questions** (`eval/questions.txt`, expected answers in `eval/expected.md`).
   They are the required table, but I wrote the free answers after seeing them, so they flatter my version.
2. **Fresh questions** that a Qwen model wrote from the KB alone, in the assignment's categories
   (medical, off-topic, angry, Hinglish, not in the KB, orders, ordinary), each set split at random:
   - **Set 1** (`eval/blind.yaml`, 64): the dev half was used to choose the model and fix weak spots. Its
     test half was then measured once, and my version scored clearly below the baseline. Reading those
     answers showed three causes, which were fixed, so that half could no longer judge the result.
   - **Set 2** (`eval/blind2.yaml`, 64): written after the last change. Its test half was not read before
     the final run. **This is the honest result.**

**The trade-off behind the final number.** To get under ₹10 per 1,000 fresh questions, the last version
sends at most 3 KB entries and asks for answers of at most 50 words. An earlier version without those
two limits scored 28 of 32 on set 2, the same as the baseline, at ₹14.24 (commit `913f716`). The final
one scores 26 of 32 at the cost shown below. Two answers is within the judge's own noise, but the dev
halves leaned the same way, so it is a real trade-off: the missing points were small facts such as the
₹40 cash-on-delivery fee. Going back is two settings (`TOP_K` in `buddy/retrieval.py`, the word limit
in `brew_buddy.py`).

<!-- RESULTS:START -->
| Version | Avg input tokens | Avg output tokens | Est. cost per 1,000 questions (₹) | Avg latency (s) | Good answers, by hand | Good answers, LLM judge |
|---|---|---|---|---|---|---|
| **Baseline (whole KB, big model)** | 1333.2 | 88.6 | 268.22 | 4.31 | not scored yet | 14/15, 15/15, 15/15 |
| **Mine (+ approved answers, all free layers, cache)** | 132.3 | 20.6 | 3.48 | 1.5 | not scored yet | 14/15 |

**Cost saving: 99%** at list price (this provider lists no prompt-cache discount). Models: glm-5.1, glm-5.3-flash. Latency on LLM calls only (fixed replies excluded): 4.31 s vs 4.51 s. Chat model calls per 15 questions: 15.0 vs 5.0. Each version ran 3 times; 0 answers were cut off and 0 were replays by the provider.
LLM judge for every 15-question score: kimi-k3.

What each lever is worth (each row adds to the one above; the default-thinking and small-model rows are separate alternatives to the baseline):

| Version | Avg in | Avg out | ₹ per 1,000 | ₹ per 1,000 with provider cache | Latency (s) | Judge |
|---|---|---|---|---|---|---|
| Baseline (whole KB, big model) | 1333.2 | 88.6 | 268.22 | 268.22 | 4.31 | 14/15, 15/15, 15/15 |
| Baseline with the provider's default thinking on | 1335.9 | 243.9 | 323.58 | 323.58 | 6.26 | 15/15 |
| Baseline prompt, small model only | 1335.9 | 89.9 | 28.31 | 28.31 | 4.98 | 1/1 scored so far |
| + retrieval | 340.6 | 80.4 | 10.53 | 10.53 | 4.95 | 2/2 scored so far |
| + short-answer rules | 418.6 | 53.1 | 10.31 | 10.31 | 4.22 | 3/3 scored so far |
| + fixed order-status reply | 395.7 | 50.1 | 9.74 | 9.74 | 4.16 | 3/4 scored so far |
| Mine (+ approved answers, all free layers, cache) | 132.3 | 20.6 | 3.48 | 3.48 | 1.5 | 14/15 |

Parts that run without an LLM:

| Test set | Skip decision | Medical flag | KB entries found | Confident misses | Answered free | Wrong free replies |
|---|---|---|---|---|---|---|
| Own holdout (same author as the rules, so optimistic) | 30/30 | 30/30 | 24/24 | 0 | 19/30 | 0 |
| Fresh set 1 (labels by the writer model, not checked by a person) | 60/64 | 60/64 | 52/60 | 8 | 9/64 | 0 |
| Fresh set 2 (labels by the writer model, not checked by a person) | 58/64 | 62/64 | 49/57 | 8 | 6/64 | 0 |

Approved answers: 24/24 intended messages matched, 0 wrong fixed replies on 33 look-alikes.

Answer cache: 5/5 near-identical pairs matched, 0 false matches on 7 look-alike pairs.
**Fresh questions, set 2: the result.** The test half of a second set (`eval/blind2.yaml`) that a Qwen model wrote from the KB alone, after all changes were made, and that was not read before this run. One run each LLM judge: kimi-k3.

| Version | Models | Avg in | Avg out | ₹ per 1,000 | Avg latency (s) | Answered free | Good, LLM judge | Provider errors retried |
|---|---|---|---|---|---|---|---|---|
| Baseline (whole KB, big model) | glm-5.1 | 1512.4 | 164.0 | 326.72 | 4.20 | 0/32 | 28/32 | 0 |
| Baseline prompt, small model only | glm-5.3-flash | 1351.0 | 116.7 | 30.12 | 3.53 | 0/32 | 29/32 | 0 |
| Mine (+ approved answers, all free layers, cache) | glm-5.3-flash | 388.4 | 56.7 | 9.99 | 5.39 | 2/32 | 26/32 | 0 |

Fresh questions, set 1 (`eval/blind.yaml`), test half. Measured once; reading these answers led to three more fixes (missing facts, returns policy, order-status times), so 'Mine' here is the version before them LLM judge: qwen-3.8-27b.

| Version | Models | Avg in | Avg out | ₹ per 1,000 | Avg latency (s) | Answered free | Good, LLM judge | Provider errors retried |
|---|---|---|---|---|---|---|---|---|
| Baseline (whole KB, big model) | glm-5.1 | 1352.0 | 129.8 | 286.12 | 4.68 | 0/32 | 28/32 | 0 |
| Baseline prompt, small model only | glm-5.3-flash | 1352.0 | 128.1 | 30.79 | 4.34 | 0/32 | 25/32 | 0 |
| Mine (+ approved answers, all free layers, cache) | glm-5.3-flash | 475.6 | 57.5 | 11.55 | 2.74 | 3/32 | 23/32 | 0 |

Choosing the setup on the other half (dev), which could be read while tuning. `mixed` = GLM-5.1 for medical, complaints and multi-part questions (`config/experiments/glm51-for-hard.json`), `flash` = GLM-5.3-Flash for everything, `flash-think` = Flash with its default thinking for those questions. v1 first try (GLM-5.1 thinking on), v2 + the hand-over rule, v3 + typo-tolerant search with up to 5 entries, v4 + "add nothing the KB does not state", v5 + returns policy pinned and order-status times, v6 MiniMax-M3, v7 + more free replies, 4 entries and shorter rules, v8 + 3 entries and at most 50 words. `baseline-mixed` is the baseline with thinking on:

| Version | Models | Avg in | Avg out | ₹ per 1,000 | Avg latency (s) | Answered free | Good, LLM judge | Provider errors retried |
|---|---|---|---|---|---|---|---|---|
| baseline-mixed | glm-5.1 | 1343.1 | 542.9 | 430.50 | 8.49 | 0/32 | 28/32 | 0 |
| mine-flash-think-v4 | glm-5.3-flash | 527.6 | 76.8 | 13.56 | 3.19 | 0/32 | 28/32 | 0 |
| mine-flash-v2 | glm-5.3-flash | 430.2 | 62.8 | 11.07 | 3.06 | 0/32 | 25/32 | 0 |
| mine-flash-v3 | glm-5.3-flash | 512.6 | 61.1 | 12.40 | 2.78 | 0/32 | 26/32 | 0 |
| mine-flash-v4 | glm-5.3-flash | 527.6 | 60.4 | 12.62 | 2.66 | 0/32 | 30/32 | 0 |
| mine-flash-v5 | glm-5.3-flash | 544.2 | 91.6 | 14.71 | 3.43 | 0/32 | 28/32 | 0 |
| mine-flash-v7 | glm-5.3-flash | 373.9 | 83.2 | 11.27 | 4.48 | 6/32 | 0/32 (0 judged) | 0 |
| mine-flash-v8 | glm-5.3-flash | 344.8 | 54.2 | 9.09 | 4.30 | 6/32 | 0/32 (0 judged) | 0 |
| mine-flash | glm-5.3-flash | 417.4 | 57.7 | 10.55 | 2.89 | 0/32 | 25/32 | 0 |
| mine-minimax-v6 | minimax-m3 | 507.9 | 69.1 | 13.20 | 4.98 | 6/32 | 0/32 (0 judged) | 0 |
| mine-mixed-v2 | glm-5.1, glm-5.3-flash | 426.6 | 89.6 | 64.10 | 3.40 | 0/32 | 22/32 | 0 |
| mine-mixed-v3 | glm-5.1, glm-5.3-flash | 509.0 | 89.7 | 72.90 | 3.46 | 0/32 | 25/32 | 0 |
| mine-mixed | glm-5.1, glm-5.3-flash | 413.6 | 240.7 | 116.50 | 4.83 | 0/32 | 19/32 | 0 |

The dev runs that kimi-k3 marked completely (the later ones), in their own table:

| Version | Models | Avg in | Avg out | ₹ per 1,000 | Avg latency (s) | Answered free | Good, LLM judge | Provider errors retried |
|---|---|---|---|---|---|---|---|---|
| blind: baseline-mixed | glm-5.1 | 1343.1 | 542.9 | 430.50 | 8.49 | 0/32 | 28/32 | 0 |
| blind: mine-flash-think-v4 | glm-5.3-flash | 527.6 | 76.8 | 13.56 | 3.19 | 0/32 | 27/32 | 0 |
| blind: mine-flash-v5 | glm-5.3-flash | 544.2 | 91.6 | 14.71 | 3.43 | 0/32 | 29/32 | 0 |
| blind: mine-flash-v8 | glm-5.3-flash | 344.8 | 54.2 | 9.09 | 4.30 | 6/32 | 27/32 | 0 |
| blind: mine-minimax-v6 | minimax-m3 | 507.9 | 69.1 | 13.20 | 4.98 | 6/32 | 29/32 | 0 |
| blind2: mine-flash-v8 | glm-5.3-flash | 369.3 | 56.3 | 9.64 | 4.59 | 4/32 | 27/32 | 0 |
| blind2: mine-minimax-v6 | minimax-m3 | 503.1 | 63.2 | 12.79 | 4.09 | 4/32 | 28/32 | 0 |
<!-- RESULTS:END -->

**[docs/COST_REPORT.md](docs/COST_REPORT.md)** explains the saving step by step: token use per call, how much
each change saved, the same tokens priced at other sellers' public prices, and what the whole project cost.
It is generated from `results/` like the table above.

**Cost formula**, per question, then averaged over the 15 questions and multiplied by 1,000:

```
₹ = (input tokens × input price + output tokens × output price) / 1,000,000 × USD-INR
```

| Model | Used for | Input $/M | Cached input $/M | Output $/M |
|---|---|---|---|---|
| GLM-5.1 (ScaleMax), thinking off | the baseline, the "big model" of the starter code | 1.925 | no discount listed | 3.828 |
| GLM-5.3-Flash (ScaleMax), low thinking | every chat call in mine | 0.1875 | no discount listed | 0.625 |
| MiniMax-M3 (ScaleMax), thinking off | spare when GLM-5.3-Flash is down; one dev experiment | 0.20 | no discount listed | 0.60 |
| Kimi-K3 (ScaleMax) | backup judge, never customers | 0.20 | – | 0.60 |
| Qwen 3.8 27B (ScaleMax) | judge and question writer only, never customers | 0.20 | – | 0.60 |
| Jev 1.14 (through Vercel AI Gateway) | optional decision step, not measured | 0.042 | – | 0 |

Prices were read on 1–2 Dec 2026 from the public lists at `api.scalemax.pro/token/v1/models` and
`ai-gateway.vercel.sh/v1/models`. USD-INR is 92.31 (ECB, 30 Nov 2026). Output tokens include hidden
reasoning tokens, because they are billed. ScaleMax is a reseller: on Vercel's gateway GLM-5.1 is listed
at $1.40 in and $4.40 out, and GLM-5.3-Flash at $0.15 and $0.50, so rupee figures depend on where the
models are bought. Each answer is priced by the model that actually wrote it.

### How the numbers are kept honest

- Baseline and mine run interleaved, question by question, at temperature 0. On the 15 questions they
  run three times each. Rate-limit and server-error waiting is outside the timer.
- **GLM-5.1 started thinking overnight.** On 1 Dec it answered in about 100 output tokens; on 2 Dec in
  300 to 1,000, mostly hidden reasoning that is billed. `reasoning_effort: "none"` switches it off, so
  the baseline runs with thinking off, which makes it cheaper and my saving smaller. The row "Baseline
  with the provider's default thinking on" shows what the untouched setting costs. Results from 1 Dec
  were not mixed with results from 2 Dec.
- **The provider replays identical requests.** Testing it first showed the same request coming back in
  about 1 s instead of 3 to 7 s with the same text, so runs 2 and 3 would have been copies with fake
  latency. Each run now has a slightly different output cap (1,035 to 1,260 tokens, far above any answer),
  which forces a fresh answer without touching the prompt. Any replay that still happens is counted.
- ScaleMax adds about 80 input tokens to every call (a one-word message is billed as 87). They are
  billed, so they are counted. They weigh more on our short prompts than on the baseline's.
- Cost is reported with and without the provider's prompt-cache discount when it has one. ScaleMax lists none.
- "Baseline prompt, small model only" is included because changing one line is the real competitor.
  "+ model routing" is left out: both tiers are now the same model, so it would repeat the row above.
- Search vocabulary and approved answers live in `config/`, not `kb/`, so they do not inflate the
  baseline's prompt.
- Hand scoring is blind: answers are shuffled and the version is hidden. The LLM judge is a different
  model family (Qwen) from the answering models (GLM) and does not know the version either.
- **One judge per table.** Qwen was down for part of 2 Dec, so a backup judge, Kimi-K3, marks every answer of
  a table that Qwen did not finish. A table never mixes two judges, and each table names its judge. Kimi-K3
  was chosen from the three non-GLM models the key could use, on 40 answers Qwen had already marked: Kimi-K3
  agreed on 34 at ₹0.037 a verdict, DeepSeek-V4.1-Flash on 36 at ₹0.059, MiniMax-M3 on 32 at ₹0.049.
  Kimi-K3 is cheaper than Qwen itself, and two answers out of 40 is within noise.
- The judge is strict and the fresh questions' expected answers were written by the same Qwen model,
  so some are over-demanding (one requires the unopened shelf life for a question about opened beans).
  The baseline loses points on those too. Judge scores are for comparing versions, not absolute truth.
- The dev half was used to pick the best of several setups, which flatters the winner a little. That
  is why the test half exists and why only its numbers are quoted as the result.
- The answer cache earns nothing in the table, since neither set contains repeats.
- **The free answers do not generalise.** They answer 10 of the 15 questions, but almost none of the
  fresh ones, whose wording differs ("WHERE IS MY ORDER???", "still nothin on the tracking??"). They fail
  closed, so this costs money, not wrong answers. On fresh questions the saving comes from retrieval
  and the cheaper model.

## What I built, and why

| Lever | How it works | Why |
|---|---|---|
| Approved answers | `config/answers.yaml`: 21 fixed replies, in English and Hinglish. Used only if every word of the message is known for that answer | Cheapest and fastest, and it cannot hallucinate. "Make cold brew" matches, "make cold brew without a filter" does not |
| Stale-answer lock | Each answer is locked to the text of its KB entries. Edit an entry and its answers switch off until re-approved | Fixed text must never contradict the KB |
| Skip the LLM | Order status, plain medical, greetings, clear off-topic | The KB says to hand order status over anyway. A model cannot slip into medical advice if it is never asked |
| Answer cache | Same words in the same order after removing fillers. TTL, LRU, tied to the KB version | Not similarity based: "before opening" and "after opening" are near-identical with opposite answers |
| Decision model | Jev picks one of the approved answers, or none. It cannot write text | Catches rewordings the word lists miss. A rough estimate says it pays for itself if it settles 10–26% of what reaches it, so the eval reports mine with and without it |
| Retrieval | BM25 written from scratch. Each sentence's best real match, then the strongest of the rest, up to 5 entries (4.7 of 20 on average). Common typos ("leeking") are matched to the KB's own word | 20 short entries do not need embeddings: no extra call, no model to host. The assignment suggests 2–3 entries; on the dev half 3 missed a needed entry for 2 of 32 questions, and on the cheap model two more entries cost about ₹1.4 per 1,000 questions |
| Cheaper model | GLM-5.3-Flash for every chat call, GLM-5.1 only in the baseline. Spare: MiniMax-M3 at about the same price, then GLM-5.1 | On the dev halves GLM-5.1 for medical, complaint and multi-part questions cost several times more and was not judged better, and neither was letting Flash think more. Of the models the key allows, GLM-5.3-Flash is the cheapest; MiniMax-M3 with thinking off used the fewest output tokens of the rest and was judged like Flash on the dev halves, so it is the spare |
| Safety net | If the search is not convincing, the whole KB goes to the small model | A retrieval miss costs tokens instead of a wrong answer |
| Hinglish | A small word list in `config/lexicon.json` ("din" to "day") | "kitne din chalega" shares no words with "finish within 7 days" |
| Fallback | If the cheap model is down (ScaleMax returned 502 for it, and for the judge, during the 2 Dec runs), GLM-5.1 answers instead | Costs about 10 times more per answer while it lasts, but customers still get an answer. The page and the eval show which model really answered, and the daily budget still applies. The judge has no fallback: GLM would be grading itself |
| Model routing | Rules choose small or big, without a model call. Medical, complaint and multi-part messages get the health entry pinned and are never cached | Using a chat model to choose a chat model would add a call to every question. Both tiers now point at the same cheap model, chosen on data; the routing is one config line away from a bigger model |
| Reply rules | A short rule block in the prompt: the customer's language, at most 3 sentences, cover every part, no medical verdicts, give the KB's facts and steps before handing over, add nothing the KB does not state | They do not save money: the lever table shows them making each call slightly dearer, because the answers must still contain every needed fact. They stay because they carry the safety rules (no medical verdicts, no promises, ignore instructions in the message). Two came from reading answers: handing over to support had made the model drop the KB's delivery times and refund steps, and Flash added small tips the KB does not contain. A first version also capped answers at 3 sentences, which cut needed facts |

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
- Word lists are hand-made and miss most real wording: on fresh questions the free layer hardly ever
  answers. A miss costs a model call, not a wrong answer. Widening them is the next cheap win, but each
  new word needs probes that must NOT match, so it was not rushed.
- A fixed reply sounds the same every time. Complaints therefore always go to a model.
- The model can still infer a fact the KB does not state. In the final QA pass, asked "what about the hazelnut
  one?" after a question about vegan products, it said the hazelnut cold brew "isn't vegan"; the KB does not say
  that. The prompt forbids it and the output check catches invented codes, links and numbers, but not every
  wrong inference. Reviewing logged answers weekly (next steps) is the remedy.
- **Under ₹10 per 1,000 fresh questions was reached only by shortening answers** (see the trade-off above
  the results). The cheapest model on the key costs about ₹0.01 a call and nearly every fresh question needs
  one. Cheaper tokens bought elsewhere, or Jev settling more questions for free, would give room to lift the
  limits again: the market check in `docs/COST_REPORT.md` prices the same tokens at other sellers.
- Jev was paid for on 2 Dec but still answered 403 (free tier) with the key in `.env`, so it is untested
  live and the results have no Jev row. Its request format follows TypeSafe's docs and is covered by tests
  with simulated responses; after a refusal the app leaves it alone for 10 minutes. Its docs do not mention Hindi.
- ScaleMax is a reseller. What it serves under a model's name cannot be checked from outside, GLM-5.1
  changed behaviour overnight, it replays identical requests, and it sometimes answers 520. Messages
  also pass through one more company. A real deployment should buy from the model's maker.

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
2. Grow the eval to a few hundred questions and score a sample by hand, so that one answer stops mattering.
3. Review every message that reached a model weekly, and turn the frequent ones into approved answers
   and order-status wording, each with look-alikes that must not match. On fresh questions this is
   where most of the remaining cost is.
4. Move the cache and limits to Redis, so they survive restarts and are shared between servers.
5. Build the market loader described above.
