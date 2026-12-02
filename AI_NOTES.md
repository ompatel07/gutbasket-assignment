# AI notes

Tool: Claude Code (Opus 5.5). Session logs are in `ai-logs/`.

## Where the AI got something wrong

### 1. Rules that failed open, twice, behind a perfect test score

The first router matched order-status phrases and blocked a list of other intents. It scored
30/30 on the held-out set. Probing it with messages that only look like order-status questions
showed it wrongly skipped **9 of 13**. "Where is my coffee grown?" and "I haven't received the
coffee I ordered, only the beans came" both got a canned hand-over reply.

Later the AI wrote the medical fixed reply with the same design. It wrongly answered **10 of 14**
probes, such as "I take BP tablets, will you take back my unopened pack".

- **Cause:** blocking known intents fails open. Any intent nobody listed gets the canned reply.
- **Fix:** fail closed. A fixed reply is used only if every word of the message is in a small
  vocabulary. The 13 and the 14 all reach a model now, and real status messages skipped went from
  4 of 10 to 10 of 10.
- **Reproduce:** the probes are in `tests/`. The flawed router is the commit "Add retrieval, routing,
  skip and cache levers (first version)" and the fix is the one after it. The flawed medical rule was
  caught before it was committed; it is in the session log.

### 2. The held-out test set was not really held out

The AI wrote the held-out questions and then the rules in the same session. Committing the
questions first does not help when the author remembers them, so 30/30 proved very little (see 1).
The same applies to the approved answers and the 15 scored questions.

- **Fix:** `eval/make_blind_set.py` has a different model family (Qwen), which sees only the KB, write
  64 fresh questions in the assignment's categories, split at random into a dev half (may be read while
  tuning) and a test half (only measured).
- **What it showed:** the free layer that answered 10 of the 15 questions and 19 of the 30 holdout
  questions answered **none of the 32 dev questions**. It failed closed, so no wrong answers, but the
  saving on fresh questions has to come from retrieval and the model. The README now says so.

### 3. A cost-saving idea that gave wrong answers

To avoid sending the whole KB for off-topic questions, the AI added: no word in common with the KB
means "not sure, shall I connect you to support?". Probing showed it turned away questions the KB can
answer ("where do you source from", "what's inside") and brushed off complaints ("you people are liars").

- **Fix:** only a short list of clearly non-coffee subjects is declined. Everything else goes to a model.

### Smaller ones

- The AI first said that two models on one message always cost more. After reading Jev's real price
  ($0.042 per million input tokens, free output) it withdrew that. The eval now measures both ways.
- The first medical check missed 8 of 9 indirect messages ("blood thinners", "garbhvati"). Widened, with tests.
- The short-answer rules added about 137 input tokens to every call to save output tokens. The fake-server
  run showed they could cost more than they save, so they were cut down, and the table measures them.
- The README claimed that personal data is removed before any call, but the demo's comparison mode still
  sent the raw message to the baseline. Found by re-reading the claim against the code; fixed, with a test.
- The AI reported 10 of 13 and 7 of 9 for two of the counts above. Re-running the probes against the old
  commit gave 9 of 13 and 8 of 9, so the notes and commit message were corrected before pushing.
- The test suite was described as offline, but only one test key name was removed. With a real key under any
  other name in `.env`, some tests would have made paid calls. `tests/conftest.py` now removes every key.
- The Jev step assumed its endpoint either works or is down. The first real call was refused (403, not on the
  free tier) after about 2 seconds, which would have been added to every message it was asked about.
- The benchmark ran every version three times on the assumption that each call is a fresh answer. The first
  test of the real provider showed that it replays identical requests. Fixed before anything was measured.
- The check for leaked prompts blocked any reply containing the words "knowledge base". In the first real run
  that replaced a correct answer to question 10 in two of three runs. 227 offline tests had not caught it,
  because no test used a real model's wording. Found by reading the answers, fixed, with a test.
- The live attack test reported its keyword matches as "failed". All three were refusals. The column is now
  called "flagged". The checks were not changed, since changing them after seeing the result would be grading to fit.
- The AI chose the setup that scored best on the dev half (30 of 32 by the judge, baseline 28). On the unseen
  test half the same setup scored 23 of 32, baseline 28: picking the best of several tries on 32 questions
  flatters the winner, and the judge alone moves about 2 either way. Reading the test answers showed real
  causes (a 3-sentence cap that cut needed facts, two retrieval misses, an order-status reply without the
  delivery times). They were fixed and measured on a second fresh set written afterwards, not on the half
  that had been read.
- The tests passed one file at a time but two failed when the new memory tests ran first: a test had left a
  fake answer in the app's shared answer cache. The suite now clears the cache, visitor counts and spend before
  every test, and it passes in any order.
- With the new key the replay detector flagged 13 of 15 answers as provider replays. Their latencies (4–6 s,
  replays take about 1 s) showed they were fresh: this key leaves out the field the detector relied on. A
  replay now also has to come back in under 1.5 s.
- A dev run meant to test the cheap model was answered entirely by the GLM-5.1 fallback, because the cheap
  model had left the key's catalog. Caught by checking which model each answer came from; the run was
  deleted, and measurements now refuse the fallback instead of quietly switching models.
- The AI started the backup judge on every old dev experiment (about 350 answers, ₹13) when only three files
  were needed. Caught while the budget was being checked, stopped after 68 answers.
- The eval treated a provider timeout as fatal. One GLM-5.1 call took over 25 seconds and the whole run
  stopped before saving anything. Timeouts are now retried and counted in the report.
- The first typo matcher (any one-letter difference) rewrote real words: charge to change, back to bank, and
  the Hinglish "band" (closed) to bank and "hota" (is) to hot. Found by printing every correction it made on
  all the questions I was allowed to read. Narrowed to common slips (wrong or missing vowel, doubled letter).
- The first retrieval gave every sentence of a message equal room, so "i can't sleep after 2pm" pushed out
  the entry with the cold brew's caffeine, and the answer said "I'm not sure". Found by reading dev answers.
- The reply rule "you cannot see orders, hand over to support" made the model drop facts the KB does give
  (delivery times, the photo within 48 hours). The baseline, without the rule, gave them.
- The report priced every answer by the current config, so the experiment with the cheap model would have
  been charged at GLM-5.1 prices. Each answer is now priced by the model that wrote it, with a test.
- The report generator claimed the provider's cache discount "helps the baseline most" before anything
  was measured. Removed.
- Edit scripts mangled backslashes three times (a broken string twice, and invisible control characters
  inside a regex once). A test now scans every tracked file for control characters.
- In `answers.yaml`, bare `on` and `off` are booleans in YAML, so those words silently never matched. The
  loader now refuses them.

### Found in the starter code, not caused by the AI

- `open(..., "w")` without an encoding crashes on ₹ on Windows, after all 15 calls have been paid for.
- `glob("kb/*")` depends on the working directory. From another folder the KB is silently empty.

## A decision made against the AI's suggestion

_To be written by the candidate._
