# baseline.py: the naive version. Sends the WHOLE knowledge base every time.
#
# This is the starter code from the assignment. Only three things changed, all marked CHANGED.
import glob, time, json

import llm


def load_kb():
    text = ""
    for path in sorted(glob.glob("kb/*")):
        text += open(path, encoding="utf-8").read() + "\n"
    return text


SYSTEM_PROMPT = """You are Brew Buddy, the friendly assistant for Daily Brew coffee.
Answer ONLY using the knowledge base below. If the answer is not in it, say you are not sure and offer to connect the customer to the support team.
Never give medical advice.

KNOWLEDGE BASE:
{kb}
"""


def call_llm(system, user):
    """Plug in your provider here (Claude, OpenAI, Gemini, Groq...).
    Must return: (answer_text, input_tokens, output_tokens).
    Most provider responses include token usage; use those numbers."""
    return llm.chat(system, user, tier="baseline")  # CHANGED 1: provider plugged in (config/models.json)


def answer(question):
    kb = load_kb()
    start = time.time()
    text, tok_in, tok_out = call_llm(SYSTEM_PROMPT.format(kb=kb), question)
    return {"question": question, "answer": text,
            "input_tokens": tok_in, "output_tokens": tok_out,
            "latency_s": round(time.time() - start, 2)}


if __name__ == "__main__":
    questions = [q.strip() for q in open("eval/questions.txt", encoding="utf-8") if q.strip()]
    # CHANGED 2: wait out free-tier rate limits (outside answer()'s timer, see llm.with_retry).
    results = [llm.with_retry(answer, q) for q in questions]
    # CHANGED 3: encoding="utf-8". Without it, Windows uses cp1252 and crashes on the rupee
    # sign, after all 15 paid calls have already been made.
    json.dump(results, open("results_baseline.json", "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print("done:", len(results), "questions")
