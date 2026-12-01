# Daily Brew take-home: instructions for the AI tool

Made-up coffee brand. This repo holds Part B (mandatory): make the Brew Buddy assistant cheaper
without making answers worse, and prove it with numbers. One other part (A or C) comes later in
its own folder and must not touch Part B files.

## Structure

- `baseline.py`: the assignment's starter code. Do not rewrite it. Changes are marked `CHANGED`.
- `brew_buddy.py`: our version, same `answer(question) -> dict` contract, built on `baseline.py`.
- `buddy/`: `router.py` (no-LLM routing), `retrieval.py` (BM25 from scratch), `cache.py`, `text.py`, `web.py` (demo API logic).
- `llm.py`: the ONLY file that calls a model provider. Models, providers and prices: `config/models.json`.
- `config/lexicon.json`: stopwords, synonyms, Hinglish vocabulary.
- `kb/`: knowledge base. `eval/`: questions, expected answers, runners. `results/`: raw outputs.
- `api/ask.py` + `public/`: Vercel demo. `dev_server.py`: the same demo locally.

## Commands

- Tests (offline, no key): `python -m pytest -q`
- Router / retrieval / cache check (offline): `python -m eval.offline`
- Baseline alone: `python baseline.py`
- Full measurement: `python -m eval.run`, then `python -m eval.judge`, `python -m eval.hand_score`, `python -m eval.report`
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
- Do not edit `eval/questions.txt`, `eval/expected.md` or `eval/holdout.yaml` to make a score better.
- Do not count rate-limit waiting as latency, and do not let the answer cache survive between eval repeats.
- Do not loosen the order-status skip. It must fail closed: an unknown word means the LLM answers.
- Do not give medical advice in any fixed reply, and never cache medical or order-specific answers.
- Do not fill in hand scores or claim a person checked something they did not.
