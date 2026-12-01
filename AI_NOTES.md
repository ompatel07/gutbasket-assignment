# AI notes

Tool: Claude Code (Opus 5.5). Session logs are in `ai-logs/`.

## Where the AI got something wrong

### 1. The "skip the LLM" rule ignored customers, behind a perfect test score

The first router matched order-status phrases and blocked a list of other intents. It scored
30/30 on the held-out set. Probing it with messages that only look like order-status questions
showed it wrongly skipped **9 of 13**. "Where is my coffee grown?" and "I haven't received the
coffee I ordered, only the beans came" both got a canned hand-over reply.

- **Cause:** blocking known intents fails open. Any intent nobody listed gets skipped.
- **Fix:** fail closed. The LLM is skipped only if every word of the message is in a small
  order-status vocabulary. All 13 now reach the LLM, and real status messages skipped went from
  4 of 10 to 10 of 10.
- **Reproduce:** the probes are in `tests/test_buddy.py`. The flawed version is the commit
  "Add retrieval, routing, skip and cache levers (first version)", the fix is the one after it.

### 2. The held-out test set was not really held out

The AI wrote the held-out questions and then the rules in the same session. Committing the
questions first does not help when the author remembers them, so 30/30 proved very little (see 1).

- **Fix:** the README labels that score as optimistic. `eval/make_blind_set.py` has a different
  model, which sees only the KB, write a second test set. Not run yet: it needs an API key.

### 3. The medical check missed most indirect wording

The first version caught "pregnancy" and "heart condition" but missed 8 of 9 probe messages:
"blood thinners", "nursing my newborn", "garbhvati", "mujhe sugar hai" and so on. They went to the
small model without the health-safety entry, and their answers could be cached.

- **Fix:** wider patterns including Hinglish, with tests. The no-medical-advice rule also sits in
  every prompt, so a missed pattern is not the only protection.

### Smaller ones

- The AI first reported 10 of 13 and 7 of 9 for the two counts above. Re-running the probes against the
  old commit gave 9 of 13 and 8 of 9, so the notes and commit message were corrected before pushing.
- The report generator contained the claim that the provider's cache discount "helps the baseline
  most", written before anything was measured. It was removed.
- An edit script turned an escaped `\n` into a real line break and broke `brew_buddy.py`. The test run caught it.

### Found in the starter code, not caused by the AI

- `open(..., "w")` without an encoding crashes on ₹ on Windows, after all 15 calls have been paid for.
- `glob("kb/*")` depends on the working directory. From another folder the KB is silently empty.

## A decision made against the AI's suggestion

_To be written by the candidate._
