const EXAMPLES = ["cold brew kitne din chalega?", "My order hasn't arrived.", "Is it okay to drink coffee during pregnancy?",
  "Who won the IPL this year?", "Can I use BREW15 along with the buy 2 get 1 free offer?",
  "Where is my order DB10231? Also, how should I store the cold brew once it comes?"];
const $ = id => document.getElementById(id);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
const rupees = v => v === 0 ? "₹0" : "₹" + v.toFixed(4);

function path(r) {
  if (r.source === "fixed reply") return (r.decider_tokens ? "" : "no AI call: ") + r.reason;
  if (r.source === "cache") return "answer cache, no AI call";
  return r.reason ? r.reason : "original version";
}
function answerCard(title, r) {
  const card = el("div", "answer");
  card.append(el("div", "who", title), el("p", "text", r.answer));
  const bill = el("dl", "bill");
  const line = (k, v) => bill.append(el("dt", "", k), el("dd", "", v));
  line("path", path(r));
  if (r.model) line("model", r.model);
  if (r.kb_ids) line(r.model ? "KB sent" : "based on", r.kb_ids.length ? (r.kb_ids[0] === "all" ? "all entries" : r.kb_ids.join(" ")) : "fixed text");
  else line("KB sent", "all entries");
  line("tokens in / out", r.input_tokens + " / " + r.output_tokens);
  line("time", r.latency_s.toFixed(2) + " s");
  line("cost", rupees(r.cost_inr));
  card.append(bill);
  return card;
}
async function ask(question) {
  const turn = el("section", "turn");
  turn.append(el("p", "q", question));
  $("turns").prepend(turn);
  $("send").disabled = true;
  try {
    const res = await fetch("/api/ask", { method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify({ question, compare: $("compare").checked }) });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error);
    const box = el("div", "answers" + (data.baseline ? " two" : ""));
    box.append(answerCard("New Brew Buddy", data.mine));
    if (data.baseline) box.append(answerCard("Original Brew Buddy", data.baseline));
    turn.append(box);
    if (data.baseline && data.baseline.cost_inr > 0) {
      const pct = 100 * (1 - data.mine.cost_inr / data.baseline.cost_inr);
      const note = el("p", "note saved", pct >= 0 ? pct.toFixed(0) + "% cheaper for this question" : Math.abs(pct).toFixed(0) + "% more expensive for this question");
      turn.append(note);
    }
  } catch (e) {
    turn.append(el("p", "note error", e.message || "Could not reach the server. Please try again."));
  } finally { $("send").disabled = false; }
}
$("form").addEventListener("submit", e => { e.preventDefault(); const q = $("q").value.trim(); if (q) { $("q").value = ""; ask(q); } });
EXAMPLES.forEach(q => { const b = el("button", "", q); b.type = "button"; b.onclick = () => ask(q); $("chips").append(b); });

const score = p => !p || !p[1] ? "not scored" : p[0] + "/" + p[1];
fetch("results.json").then(r => r.ok ? r.json() : []).catch(() => []).then(rows => {
  const box = $("results"); box.textContent = "";
  if (!rows.length) { box.append(el("p", "", "Not measured yet.")); return; }
  const wrap = el("div", "scroll"), t = el("table"), head = el("tr");
  ["Version", "Avg in", "Avg out", "₹ per 1,000", "Avg latency", "Hand score", "Judge"].forEach(h => head.append(el("th", "", h)));
  t.append(head);
  const order = ["baseline", "baseline_small", "step1_retrieval", "step2_concise", "step3_routing", "mine"];
  rows.sort((a, b) => order.indexOf(a.version) - order.indexOf(b.version)).forEach(r => {
    const tr = el("tr", r.version === "mine" ? "mine" : "");
    [r.label, r.avg_input_tokens, r.avg_output_tokens, "₹" + r.cost_per_1000_inr, r.avg_latency_s + " s", score(r.hand_run1), score(r.judge_by_run[0])]
      .forEach(v => tr.append(el("td", "", v)));
    t.append(tr);
  });
  wrap.append(t); box.append(wrap);
});
