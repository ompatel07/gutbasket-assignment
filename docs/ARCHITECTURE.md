# Architecture

Brew Buddy answers customer messages for a coffee brand from a small knowledge base (KB). The starter
code sends the whole KB to a big model for every message. This version asks three questions, in order
of cost: does this message need a model at all, how little can be sent, and to which model.

Measured results are in the README and in [COST_REPORT.md](COST_REPORT.md). This page explains how the
system is built and why.

## Goals and constraints

| Goal | How it shows up in the design |
|---|---|
| Cheaper without worse answers | Every layer is cheaper than the next and only answers when it is sure |
| Never harm a customer to save a paisa | Free answers fail closed; medical, complaints and orders get their own path |
| Prove it with numbers | Evaluation is part of the code: fresh unseen questions, one judge per table, no typed numbers |
| Swap models and providers freely | All models, prices and fallbacks live in `config/models.json`; one file talks to chat models |
| Explainable in a live interview | Standard library plus PyYAML and requests, small functions, no framework |

## The request path

```mermaid
flowchart TD
    M[Customer message<br/>+ last 2 turns from the page] --> V{Valid? rate limit,<br/>daily budget}
    V -- no --> E[Polite error, no cost]
    V -- yes --> R[Router: medical? order status?<br/>complaint? several questions?]
    R --> F{Free layer sure?<br/>every word known}
    F -- yes --> FR[Fixed reply: approved answer,<br/>order hand-over, medical, greeting,<br/>off-topic, injection refusal]
    F -- no --> C{Seen before?<br/>answer cache}
    C -- yes --> CR[Cached answer]
    C -- no --> FU{Short follow-up?<br/>'and the hazelnut one?'}
    FU -- yes --> K2[Route and search with the<br/>last question too; no cache]
    K2 --> P
    FU -- no --> J{Jev decision model<br/>sure of one approved answer?<br/>optional}
    J -- yes --> FR
    J -- no / off --> K[BM25: 2-3 best KB entries<br/>+ pinned health or returns entry]
    K --> P[Redact phone and email]
    P --> L[Cheap chat model<br/>fallback chain if it is down]
    L --> G{Output check: leaked prompt,<br/>invented code, link, phone?}
    G -- bad --> NS[Safe 'not sure' reply, not cached]
    G -- ok --> A[Answer, cached if not personal]
```

Each answer comes back as one dict, the same contract as the starter code plus the path it took:
`question, answer, input_tokens, output_tokens, latency_s, source, tier, reason, kb_ids, decider_tokens, follow_up`.

## Modules

| File | Responsibility | Talks to |
|---|---|---|
| `baseline.py` | The starter code, unchanged except three lines marked `CHANGED` | `llm.py` |
| `brew_buddy.py` | The pipeline above: `plan()` decides offline, `answer()` runs it | everything in `buddy/`, `llm.py` |
| `buddy/router.py` | Classifies a message without a model; closed vocabularies for free paths | `buddy/text.py` |
| `buddy/approved.py` | 21 approved answers, each locked to the hash of its KB entries | `config/answers.yaml` |
| `buddy/retrieval.py` | BM25 written from scratch, typo-tolerant, synonyms and Hinglish | `config/lexicon.json`, `kb/` |
| `buddy/cache.py` | Exact-meaning answer cache: TTL, LRU, keyed by KB version | none |
| `buddy/decide.py` | Jev (TypeSafe AI) picks an approved answer; pauses itself after a refusal | Vercel AI Gateway |
| `buddy/guard.py` | Redacts personal data, refuses obvious injection, checks every model answer | none |
| `buddy/memory.py` | Follow-up memory: cleans the browser's history, spots follow-ups, quotes context | `buddy/guard.py` |
| `buddy/web.py` | The demo API: input checks, per-visitor limit, daily ₹ budget, honest errors | `brew_buddy.py`, `baseline.py` |
| `llm.py` | The only file that calls a chat model: retries, fallback chain, replay handling, cost formula | providers in `config/models.json` |
| `api/ask.py`, `public/` | Vercel function and the chat page for checking answers by hand | `buddy/web.py` |
| `eval/` | Runs, judges, hand scoring, attack tests, reports | everything above |
| `tools/` | Public price snapshot, redacted AI-log export | public price lists |

Dependencies point one way: `eval/` and `api/` use the pipeline, the pipeline uses `buddy/`, and only
`llm.py` and `buddy/decide.py` make network calls.

## Key decisions

**1. Free answers fail closed.** A fixed reply is used only if every word of the message belongs to a
small vocabulary for that reply. One unknown word sends the message to a model. Two earlier designs
matched a phrase and then excluded other intents; both failed open ("Where is my coffee grown?" got an
order hand-over). A missed shortcut costs about a paisa; a wrong one ignores a customer. Every widening
of a vocabulary comes with look-alike messages that must still reach a model, as tests.

**2. BM25, not embeddings.** Twenty short entries do not need a vector database. BM25 has no extra call,
no model to host and is easy to explain. Its weak spots (typos, Hinglish, synonyms) are handled in
`config/lexicon.json` and a vowel-slip typo matcher, each found on fresh questions and kept by a test.
If the search is not convincing, the whole KB is sent: a miss costs tokens, not a wrong answer.

**3. One cheap model, routing kept.** On fresh questions a bigger model for medical and complaint
messages cost several times more and was not judged better. The router still gives those messages their
own path: the health or returns-policy entry is always sent, and their answers are never cached. Moving
them back to a bigger model is one line in `config/models.json`.

**4. Everything about models is configuration.** Provider, model id, price, thinking setting, timeout and
fallback are per role in `config/models.json`. `config/models.groq.json` runs the same code on a free
Groq key. Losing setups stay in `config/experiments/` so every experiment can be rerun.

**5. Fallback is for customers, not for measurements.** If the cheap model is down, the chain tries a
spare of about the same price, then the big model. The answer records which model wrote it, so it is
priced correctly. Measurement runs switch fallback off and fail loudly, after a run was once answered
entirely by the fallback without anyone noticing.

**6. The model is checked after it answers.** A reply that leaks the prompt or contains a coupon code,
link, email or phone number not in the KB is replaced by a safe reply and never cached. These are the
inventions that cost money or send a customer to a scammer.

**7. Approved answers cannot go stale.** Each one is locked to a hash of the KB entries it uses. Edit an
entry and its answers switch off until a person re-approves them (`python -m buddy.approved --approve`).

**8. Jev is optional and cannot slow anyone down.** It is called only for simple, non-personal
messages, only after the free layers fail, with a short timeout. A refused key pauses it for ten minutes.

**9. Memory lives in the browser, not in a database.** The chat page sends the last two exchanges with
each message (`buddy/memory.py`). The server stays stateless, which suits serverless hosting and means
there is no conversation store to secure. Memory is used only for short messages that point back ("and
the hazelnut one?"): routing, the medical check and the KB search then include the last question, and the
answer is never cached. The history is untrusted input: trimmed, redacted, injection dropped, quoted to the
model as reference, and never trusted by the output check.

**10. Honest measurement is code.** Fresh questions come from another model family that saw only the KB,
split into a dev half (tuning) and a test half (measured once). Each table is marked by one judge, never
a mix, and the judge is never the answering model's family. Runs are interleaved, rate-limit waits are
outside the timer, provider replays are defeated and counted, and the README table is written by a
script.

## Failure modes

| What fails | What the system does |
|---|---|
| Cheap model down (502, timeout, broken reply) | Retry once on the page, then the fallback chain; eval runs stop instead |
| Rate limited (429) | Wait outside the timer and retry; the page says the AI is busy |
| No key, or key out of budget | Free replies keep working; the page explains, nothing leaks |
| Provider replays an identical request | The eval changes the output cap per run and counts any replay |
| Jev refused or slow | Paused for ten minutes, or skipped after its timeout; the chat model answers |
| A KB entry changes | Its approved answers switch off until re-approved |
| Judge down or returns nothing | It asks again; the backup judge marks whole tables |
| A visitor floods the API | 12 requests a minute (a comparison counts as 3), bounded visitor table |

## Cost model

```
cost of one call = (input tokens × input price + output tokens × output price) / 1,000,000 × USD-INR
```

Three ways to pay less, all used: fewer calls (free layers, cache, Jev), fewer tokens per call (2–3 KB
entries instead of 20, terse rules, at most 50 words, thinking off or low), cheaper tokens (the cheapest
model on the key, priced per model that actually answered). [COST_REPORT.md](COST_REPORT.md) shows each
change's share of the saving and the same tokens priced at other sellers' public prices.

## Security

Customer phone numbers and emails are removed before any provider sees a message. Obvious prompt
injection gets a free refusal; subtler attacks are tested live (`eval/attacks.py`). The API accepts JSON
from its own page only, limits each visitor, and stops paid calls at a daily rupee budget. The page uses
a strict content security policy and never inserts text as HTML. Keys live in an ignored `.env`; a test
scans every tracked file for keys, and the AI-log export removes keys, emails and private words.

## Testing

| Layer | What is tested | How |
|---|---|---|
| Unit (offline, no key) | Router, approved answers, retrieval, cache, guard, cost formula, fallback, judge choice | `python -m pytest -q` |
| Probes | Messages that must, and must never, get each free reply | `tests/test_free_layers.py`, `eval/approved_cases.yaml` |
| Security | Limits, budget, redaction, injection, output checks, CSP, secrets in the repo | `tests/test_security.py` |
| Offline evaluation | Routing, retrieval coverage, free-answer accuracy on labelled sets | `python -m eval.offline` |
| Live evaluation | Cost, latency and judged quality against the baseline | `eval/run.py`, `eval/judge.py`, `eval/report.py` |

## Extending it

- **Another model or provider:** add it under `providers` and point a role at it in `config/models.json`.
- **Another market (Dubai):** a market file with KB overrides, currency, languages and its own approved
  answers; the stale-answer lock stops an Indian price reaching a Dubai customer. See the README.
- **More free answers:** add an intent to `config/answers.yaml` with its look-alikes in
  `eval/approved_cases.yaml`, run the tests, and have a person approve it.
