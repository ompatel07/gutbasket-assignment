# Cost report: how Brew Buddy got cheaper

Generated on 2026-12-02 by `python -m eval.cost_report` from `results/`. No number on this page is typed by hand. Each table's "good answers" come from one LLM judge: kimi-k3 for the 15 questions, kimi-k3 for fresh set 2. On the 153 answers both judges marked, they agreed on 150.

## 1. The result in one table

| Questions | Baseline ₹ per 1,000 | Mine ₹ per 1,000 | Cheaper by | Model calls per question | Good answers (LLM judge) |
|---|---|---|---|---|---|
| 15 assignment questions | ₹268.22 | ₹4.60 | 98% | 1.00 → 0.33 | 14/15 → 15/15 |
| Fresh set 2, unseen test half | ₹326.72 | ₹14.24 | 96% | 1.00 → 0.97 | 28/32 → 28/32 |

The fresh set is the honest number: those questions were written by another model after the last change and were not read before the run. The 15 questions flatter my version, because its free answers were written after seeing them. Judge scores move by about 2 on 32 questions from the judge alone.

## 2. The formula, and the three knobs

```
cost of one call   = (input tokens × input price + output tokens × output price) / 1,000,000 × USD-INR
₹ per 1,000 questions = 1,000 × average cost per question   (an answer with no model call costs ₹0)
```

USD-INR = 92.31 (ECB reference rate via api.frankfurter.dev, 2026-11-30). Prices are USD per million tokens from the seller's public list.

So there are only three ways to pay less, and every change in this project is one of them:

1. **Fewer model calls**: answer without a model when it is safe (approved answers, order-status hand-over, cache).
2. **Fewer tokens per call**: send at most 5 relevant KB entries instead of all 20, turn hidden thinking off.
3. **Cheaper tokens**: a smaller model where it answers as well (glm-5.3-flash input is 10× and output 6× cheaper than glm-5.1).

## 3. Token use per call

Measured on the 15 questions. Baseline and mine ran 3 times, the other rows once. "Input share" is the part of the bill paid for input tokens.

| Version | Model calls per question | Input tokens per call | Output tokens per call | Cost per call | Input share | ₹ per 1,000 questions | Judge |
|---|---|---|---|---|---|---|---|
| Baseline with the provider's default thinking on | 1.00 | 1336 | 244 | ₹0.3236 | 73% | **₹323.58** | 15/15 |
| Baseline (whole KB, big model) | 1.00 | 1333 | 89 | ₹0.2682 | 88% | **₹268.22** | 14/15 |
| Baseline prompt, small model only | 1.00 | 1336 | 86 | ₹0.0281 | 82% | **₹28.07** | 13/15 |
| + retrieval | 1.00 | 383 | 73 | ₹0.0108 | 61% | **₹10.82** | 15/15 |
| + short-answer rules | 1.00 | 514 | 67 | ₹0.0127 | 70% | **₹12.75** | 15/15 |
| + fixed order-status reply | 0.93 | 516 | 64 | ₹0.0126 | 71% | **₹11.78** | 15/15 |
| Mine (+ approved answers, all free layers, cache) | 0.33 | 506 | 87 | ₹0.0138 | 63% | **₹4.60** | 15/15 |

The same on fresh set 2 (32 unseen questions, one run each):

| Version | Model calls per question | Input tokens per call | Output tokens per call | Cost per call | Input share | ₹ per 1,000 questions | Judge |
|---|---|---|---|---|---|---|---|
| Baseline (whole KB, big model) | 1.00 | 1512 | 164 | ₹0.3267 | 82% | **₹326.72** | 28/32 |
| Baseline prompt, small model only | 1.00 | 1351 | 117 | ₹0.0301 | 78% | **₹30.12** | 29/32 |
| Mine (+ approved answers, all free layers, cache) | 0.97 | 529 | 96 | ₹0.0147 | 62% | **₹14.24** | 28/32 |

Where the baseline's 1333 input tokens per call go: about 83 are added by ScaleMax itself (a one-word message is billed as 83), so roughly 94% is the starter prompt, the whole knowledge base and the question. The knowledge base is sent again on every call: that is the main waste the baseline has.

Mine still pays the same ~80-token overhead on every call, which is a larger share of its short prompts. It is billed, so it is counted.

## 4. How each change cut the cost

Each row adds one change to the row above, on the 15 questions. The saving is counted from "Thinking off", the baseline used everywhere else. Steps measured once can move by a rupee or two between runs.

| Change | ₹ per 1,000 questions | Change in ₹ | Share of the saving | Why it works |
|---|---|---|---|---|
| Starting point: the starter code with the provider's default settings | ₹323.58 |  |  | GLM-5.1 thinks before answering: hidden output tokens, billed. |
| Thinking off | ₹268.22 | -55.36 |  | One setting, applied to the baseline AND mine, so it is not counted as my saving. |
| Same prompt on glm-5.3-flash | ₹28.07 | -240.15 | 91% | Cheaper tokens: 10× cheaper input, 6× cheaper output. |
| + retrieval: only the relevant KB entries | ₹10.82 | -17.25 | 7% | Fewer input tokens per call: BM25 sent 3.9 of 20 entries on average. |
| + reply rules | ₹12.75 | +1.93 | -1% | Adds input tokens. Kept for the safety rules (medical, promises, injection), not for cost. |
| + fixed order-status reply | ₹11.78 | -0.97 | 0% | Fewer calls: "where is my order" gets the KB's hand-over without a model. |
| + approved answers, greeting, medical and off-topic replies, cache | ₹4.60 | -7.18 | 3% | Fewer calls: 10 of the 15 questions need no model. |

From ₹268.22 to ₹4.60 per 1,000 questions. The cheaper model does most of it, retrieval most of the rest, and the free answers finish the job on questions they know.

## 5. Why the saving is smaller on fresh questions

On fresh set 2 my version made 31 model calls for 32 questions: the free answers almost never fire on new wording, so nearly the whole saving comes from cheaper tokens and fewer tokens per call. Per call it sends 529 input tokens instead of 1512, each 10× cheaper.

The one-line alternative (the baseline prompt on the cheap model) costs ₹30.12 per 1,000 questions here, against ₹14.24 for mine: retrieval and the rest cut the cheap model's bill by 53%.

The judge scored it higher than mine (29/32 against 28/32, and the judge alone moves about 2). Besides the lower cost, what my version adds is control: no medical verdicts, no invented codes or links, and personal data removed before any call.

## 6. Market check: the same tokens at other public prices

Public list prices fetched on 2026-12-02 (`results/market_prices.json`, refresh with `python tools/market_prices.py`). Our measured tokens per question are priced at each list. Different models count tokens differently, so this checks the prices, not the models.

**Does the saving depend on where the models are bought?**

| Seller | GLM-5.1 in / out | GLM-5.3-Flash in / out | 15 questions | Cheaper by | Fresh set 2 | Cheaper by |
|---|---|---|---|---|---|---|
| ScaleMax | $1.925 / $3.828 | $0.1875 / $0.625 | ₹268.22 → ₹4.60 | 98% | ₹326.72 → ₹14.24 | 96% |
| Vercel AI Gateway | $1.4 / $4.4 | $0.15 / $0.5 | ₹208.29 → ₹3.68 | 98% | ₹262.08 → ₹11.39 | 96% |

Prompt caching is the baseline's best defence: it resends the same knowledge base every time. Even if every input token were billed at Vercel's cache-read price ($0.26), the baseline would still cost ₹102.92 per 1,000 fresh questions, 9.0 times mine there without any cache (₹11.39). ScaleMax lists no cache discount.

**Cheaper models I did not test.** My version's token use on fresh set 2 at their list price. Quality is unknown until each is run through the same eval:

| Seller | Model | Input / output $ per M | Mine on fresh set 2, ₹ per 1,000 (estimate) |
|---|---|---|---|
| Vercel AI Gateway | openai/gpt-oss-20b | $0.03 / $0.14 | ₹2.62 |
| Vercel AI Gateway | zai/glm-4.7-flashx | $0.06 / $0.4 | ₹6.28 |
| ScaleMax | gpt-6-luna | $0.1 / $0.5 | ₹9.03 |
| Vercel AI Gateway | openai/gpt-oss-120b | $0.1 / $0.5 | ₹9.03 |
| Vercel AI Gateway | anthropic/claude-haiku-5.5 | $0.1 / $0.5 | ₹9.03 |
| ScaleMax | minimax-m3 | $0.2 / $0.6 | ₹14.62 |
| ScaleMax | deepseek-v4.1-flash | $0.3 / $1.2 | ₹24.50 |
| Vercel AI Gateway | deepseek/deepseek-v4.1-flash | $0.3 / $1.2 | ₹24.50 |
| Vercel AI Gateway | google/gemini-3.8-flash | $0.75 / $3.75 | ₹67.70 |

## 7. What the project cost

Recorded calls, priced at the list price of the model that answered:

| What | Model calls | Input tokens | Output tokens | Cost |
|---|---|---|---|---|
| 15 questions, 2 Dec (all versions, all runs) | 134 | 128,334 | 13,229 | ₹18.08 |
| 15 questions, 1 Dec (GLM-5.1 only, from git history) | 104 | 81,526 | 8,314 | ₹17.42 |
| Starter script `baseline.py` | 15 | 20,038 | 1,291 | ₹4.02 |
| Fresh set 1, dev half: choosing the setup | 320 | 180,861 | 43,945 | ₹24.29 |
| Fresh set 1, test half | 93 | 101,746 | 10,094 | ₹10.51 |
| Fresh set 2, test half | 95 | 108,027 | 11,962 | ₹11.87 |
| LLM judge: qwen-3.8-27b | 696 | 950,198 | 187,823 | ₹27.95 |
| LLM judge: kimi-k3 | 231 | 299,806 | 39,555 | ₹7.73 |

**Recorded total: ₹121.86.** Some calls were not saved call by call. Estimated from their number, with the token counts stated: two live attack tests, 32 calls priced as baseline calls (₹8.6); writing the two fresh sets, 16 calls of 1,600 input and 6,000 output tokens (₹5.8); about 60 connection tests, mostly one-line messages, at 800 input and 150 output tokens on GLM-5.1 (₹11.7); one fresh-set run that stopped before saving, at most a full run (₹11.9). Together about ₹38, so roughly **₹160 in all**, against the assignment's limit of ₹200.

The provider's own usage counter is not used here: the key is shared with other usage, so its totals cannot be split into this project's part.

## 8. How to explain it in one minute

1. A model call costs input tokens × price plus output tokens × price. The starter code pays for the whole knowledge base, on a big model, on every question.
2. So I attacked the three factors: fewer calls (answers that need no model), fewer tokens per call (send only the relevant KB entries, no hidden thinking), cheaper tokens (a small model that the eval showed is good enough).
3. Every free path fails closed: if it is not sure, a model answers. A missed shortcut costs a paisa; a wrong shortcut would ignore a customer.
4. I checked it on questions I had never seen. The saving held at the level shown in section 1, but most of it came from the cheaper model and retrieval, because the free answers rarely matched new wording.
5. The numbers are from a script, not typed: `python -m eval.cost_report` rebuilds this page from `results/`.

## 9. Security and trust

- This page is generated offline from committed result files and a public price snapshot. It needs no API key, and it contains no keys, no account data and no customer messages beyond the test questions.
- Spend is capped in the app: a daily ₹ budget (`DAILY_BUDGET_INR`), 12 requests a minute per visitor (a comparison counts as 3), and free answers keep working when the budget is used up.
- Phone numbers and emails are removed before any provider sees a message. Answers with invented codes, links, phone numbers or a leaked prompt are replaced and never cached.
- If the cheap model is down, GLM-5.1 answers and is priced as GLM-5.1, so an outage cannot hide a cost.
- Prices are the seller's public list prices on the day shown; the results were bought through ScaleMax, a reseller, so the same tokens bought elsewhere cost what section 6 shows.
