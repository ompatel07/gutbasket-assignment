# Daily Brew take-home: instructions for the AI tool

Made-up coffee brand. This repo holds Part B (mandatory): make the Brew Buddy assistant cheaper
without making answers worse, and prove it with numbers. One other part (A or C) comes later in
its own folder and must not touch Part B files.

## Structure

- `baseline.py`: the assignment's starter code. Do not rewrite it. Changes are marked `CHANGED`.
- `brew_buddy.py`: our version, same `answer(question) -> dict` contract, built on `baseline.py`.
- `buddy/`: `router.py` (no-LLM routing), `approved.py` (fixed answers), `retrieval.py` (BM25 from scratch), `cache.py`,
  `decide.py` (Jev), `guard.py` (PII, injection, output checks), `memory.py` (follow-ups, history from the browser),
  `text.py`, `web.py` (demo API logic and limits).
- `llm.py`: the ONLY file that calls a chat model (`buddy/decide.py` calls Jev). Models, providers and prices: `config/models.json` (`models.groq.json` is a free alternative).
- `config/lexicon.json`: stopwords, synonyms, Hinglish vocabulary. `config/answers.yaml`: approved answers.
- `kb/`: knowledge base. `eval/`: questions, expected answers, runners. `results/`: raw outputs.
- `eval/blind.yaml`: fresh questions written by another model from the KB alone, split into `dev` and `test`.
  Results in `results/blind_dev/` and `results/blind_test/`. Losing model setups: `config/experiments/`.
- `api/ask.py` + `public/`: Vercel demo. `dev_server.py`: the same demo locally.

## Commands

- Tests (offline, no key): `python -m pytest -q`
- Router / retrieval / cache check (offline): `python -m eval.offline`
- Baseline alone: `python baseline.py`
- Full measurement: `python -m eval.run`, `python -m eval.run --blind test --only baseline mine baseline_small`,
  then `python -m eval.judge`, `python -m eval.hand_score`, `python -m eval.report`, `python -m eval.cost_report`
- Public price snapshot for the cost report (no key): `python tools/market_prices.py`
- Trying a setup on the dev half: `MODELS_CONFIG=config/experiments/<file> python -m eval.run --blind dev --only mine --tag <name>`
- Demo: `python dev_server.py`

## Conventions

- Python 3.10+, standard library plus PyYAML and requests. Ask before adding a dependency.
- Always pass `encoding="utf-8"` when opening files: Windows defaults to cp1252 and breaks on ₹.
- Small functions, plain names. The owner must be able to explain every line in a live interview.
- A behaviour change needs a test. Every router bug becomes a test case.

## Do not

- Do not put keys in code, in chat or in commits. Keys live in `.env` only.
- Do not add anything to `kb/` except KB entries with `id`, `topic`, `text`. The baseline sends
  every file in that folder, so extra text there would inflate the baseline and fake our savings.
  No sub-folders either: the starter's `glob("kb/*")` would crash on them.
- Do not type numbers into the README results block. `eval/report.py` writes it from `results/`.
- Do not edit `eval/questions.txt`, `eval/expected.md`, `eval/holdout.yaml` or `eval/blind.yaml` to make a score better.
- Do not read or tune on the `test` half of `eval/blind.yaml`. Tune on `dev`; measure `test` only for the final result.
- Do not give the baseline a worse setting than our version (model settings such as thinking must match).
- Do not let a measurement run use the fallback chain (`llm.allow_fallback` is off in `eval/run.py`), and keep
  the spare model about as cheap as the main one, so an outage does not multiply the cost.
- Do not mix judges inside one table, and never let a GLM model judge (it writes the answers). The backup judge
  (`judge_backup`) marks whole tables; `eval/report.py` picks one judge per table.
- Do not count rate-limit waiting as latency, and do not let the answer cache survive between eval repeats.
- Do not loosen any fixed reply. They must fail closed: an unknown word means a model answers. Never go back to
  "match a phrase, then block other intents". It failed twice (see AI_NOTES.md).
- Do not run `python -m buddy.approved --approve` yourself. It means a person has read the affected answers.
- Do not send a raw customer message to a provider. Use `guard.redact()`.
- Do not put inline scripts or styles in `public/`: the content security policy blocks them.
- Do not write edit scripts that contain backslashes. Use the edit tool.
- Do not give medical advice in any fixed reply, and never cache medical or order-specific answers.
- Do not fill in hand scores or claim a person checked something they did not.
