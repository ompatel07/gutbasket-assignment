// Brew Buddy chat page. Plain JS, no libraries. All text goes in through textContent, never as HTML.
const EXAMPLES = ["cold brew kitne din chalega?", "My order hasn't arrived.", "Is it okay to drink coffee during pregnancy?",
  "WORST service ever!!! half the bottles came leaking", "Who won the IPL this year?",
  "Can I use BREW15 along with the buy 2 get 1 free offer?", "call me on 9876500011, how strong is the dark roast?"];
const STORE = "brew-buddy-checks";
const $ = id => document.getElementById(id);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
const rupees = v => v === 0 ? "₹0" : "₹" + v.toFixed(4);
let samples = [];
// Spend per version, so the original's comparison cost never inflates the new bot's numbers.
const spend = { "New Brew Buddy": { inr: 0, messages: 0 }, "Original Brew Buddy": { inr: 0, messages: 0 } };
let history = [];  // the last turns, sent with each message for follow-ups; kept only in this tab
const MAX_TURNS = 2;
let checks = JSON.parse(localStorage.getItem(STORE) || "[]");

// --- one reply bubble ------------------------------------------------------------------------
function path(r) {
  if (r.source === "fixed reply") return r.reason;
  if (r.source === "cache") return "answer cache";
  return r.reason || "whole knowledge base";
}

function details(r, sentAs, expected) {
  const box = el("details");
  box.append(el("summary", "", "Details: what was sent and why"));
  const bill = el("dl", "bill");
  const line = (k, v) => bill.append(el("dt", "", k), el("dd", "", v));
  line("path", path(r));
  line("model", r.model || "none (no AI call)");
  line("tokens in / out", r.input_tokens + " / " + r.output_tokens);
  line("time", r.latency_s.toFixed(2) + " s");
  line("cost", rupees(r.cost_inr));
  if (sentAs) line("providers saw", sentAs);
  box.append(bill);
  if (r.kb && r.kb.length) {
    box.append(el("p", "muted small", r.model ? "Knowledge-base entries the model was given:" : "Based on these knowledge-base entries:"));
    const list = el("ul", "kb");
    r.kb.forEach(e => { const li = el("li"); li.append(el("b", "", e.id + " " + e.topic + ": "), document.createTextNode(e.text)); list.append(li); });
    box.append(list);
  } else if (!r.model) {
    box.append(el("p", "muted small", "A fixed reply written in advance, sent without any AI call."));
  } else if (!r.kb) {
    box.append(el("p", "muted small", "The original version sends the whole knowledge base."));
  }
  if (expected) box.append(el("p", "expected", "A good answer should: " + expected));
  return box;
}

function verdict(entry) {
  const row = el("div", "verdict");
  const good = el("button", "good", "Good"), bad = el("button", "bad", "Bad");
  const note = el("input"); note.placeholder = "why? (optional)"; note.maxLength = 200;
  [good, bad].forEach(b => { b.type = "button"; b.setAttribute("aria-pressed", "false"); });
  const save = isGood => {
    good.setAttribute("aria-pressed", String(isGood)); bad.setAttribute("aria-pressed", String(!isGood));
    entry.good = isGood; entry.note = note.value.trim();
    checks = checks.filter(c => c.id !== entry.id).concat([entry]);
    storeChecks();
  };
  good.onclick = () => save(true); bad.onclick = () => save(false);
  note.onchange = () => { if (entry.good !== undefined) save(entry.good); };
  row.append(good, bad, note);
  return row;
}

function bubble(title, r, question, sentAs, expected) {
  const box = el("div", "msg bot");
  box.append(el("div", "who", title), el("p", "text", r.answer));
  const meta = el("div", "meta");
  meta.append(el("span", r.model ? "tag ai" : "tag free", r.model ? "AI: " + r.model : "no AI call"));
  if (r.follow_up) meta.append(el("span", "tag memory", "used earlier messages"));
  meta.append(document.createTextNode(path(r) + " · " + rupees(r.cost_inr) + " · " + r.latency_s.toFixed(2) + " s"));
  box.append(meta, details(r, sentAs, expected));
  box.append(verdict({ id: Date.now() + title, time: new Date().toISOString(), version: title, question, answer: r.answer,
    path: path(r), model: r.model, cost_inr: r.cost_inr, expected: expected || null }));
  spend[title].inr += r.cost_inr || 0;
  spend[title].messages += 1;
  showSpend();
  return box;
}

function showSpend() {
  const mine = spend["New Brew Buddy"], orig = spend["Original Brew Buddy"];
  const avg = mine.messages ? mine.inr / mine.messages : 0;
  $("spent").textContent = mine.messages
    ? `New Brew Buddy: ${rupees(mine.inr)} for ${mine.messages} message${mine.messages > 1 ? "s" : ""}, ` +
      `average ${rupees(avg)} a message (₹${(1000 * avg).toFixed(2)} per 1,000)`
    : "New Brew Buddy: nothing spent yet";
  $("spent-orig").textContent = orig.messages
    ? `Original, for comparison only: ${rupees(orig.inr)} for ${orig.messages} (average ${rupees(orig.inr / orig.messages)})` : "";
}

// --- chat ------------------------------------------------------------------------------------
function scrollDown() { $("thread").scrollTop = $("thread").scrollHeight; }

async function ask(question, expected) {
  const me = el("div", "msg me"); me.append(el("div", "who", "Customer"), el("p", "text", question));
  const wait = el("p", "note thinking", "Brew Buddy is answering…");
  $("thread").append(me, wait); scrollDown();
  $("send").disabled = true;
  try {
    const res = await fetch("/api/ask", { method: "POST", headers: { "content-type": "application/json" },
      // A random test question stands alone (and is answered exactly as in the measurement): no history.
      body: JSON.stringify({ question, compare: $("compare").checked, history: expected ? [] : history }) });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error);
    history = history.concat([{ question, answer: data.mine.answer.slice(0, 300) }]).slice(-MAX_TURNS);
    const pair = el("div", "pair" + (data.baseline ? " two" : ""));
    pair.append(bubble("New Brew Buddy", data.mine, question, data.sent_as, expected));
    if (data.baseline) pair.append(bubble("Original Brew Buddy", data.baseline, question, data.sent_as, expected));
    wait.replaceWith(pair);
    if (data.baseline && data.baseline.cost_inr > 0) {
      const pct = 100 * (1 - data.mine.cost_inr / data.baseline.cost_inr);
      pair.after(el("p", "note saved", pct >= 0 ? pct.toFixed(0) + "% cheaper for this message" : Math.abs(pct).toFixed(0) + "% more expensive for this message"));
    }
  } catch (e) {
    wait.replaceWith(el("p", "note error", e.message || "Could not reach the server. Please try again."));
  } finally { $("send").disabled = false; scrollDown(); }
}

$("form").addEventListener("submit", e => { e.preventDefault(); const q = $("q").value.trim(); if (q) { $("q").value = ""; ask(q); } });
EXAMPLES.forEach(q => { const b = el("button", "", q); b.type = "button"; b.onclick = () => ask(q); $("chips").append(b); });
$("random").onclick = () => {
  if (!samples.length) return ask(EXAMPLES[Math.floor(Math.random() * EXAMPLES.length)]);
  const s = samples[Math.floor(Math.random() * samples.length)];
  ask(s.q, s.good);
};
fetch("samples.json").then(r => r.ok ? r.json() : []).catch(() => []).then(rows => { samples = rows; });
$("newchat").onclick = () => {
  history = [];
  [...$("thread").children].slice(1).forEach(c => c.remove());  // keep the greeting
};

// --- checks panel ----------------------------------------------------------------------------
function storeChecks() { localStorage.setItem(STORE, JSON.stringify(checks)); showChecks(); }

function showChecks() {
  const list = $("checklist"); list.textContent = "";
  const count = (v, g) => checks.filter(c => c.version === v && c.good === g).length;
  $("tally").textContent = checks.length
    ? "New: " + count("New Brew Buddy", true) + " good, " + count("New Brew Buddy", false) + " bad" +
      (checks.some(c => c.version !== "New Brew Buddy") ? " · Original: " + count("Original Brew Buddy", true) + " good, " + count("Original Brew Buddy", false) + " bad" : "")
    : "No answers checked yet.";
  checks.slice().reverse().forEach(c => {
    const li = el("li");
    li.append(el("span", c.good ? "g" : "b", c.good ? "Good " : "Bad "),
      document.createTextNode((c.version === "New Brew Buddy" ? "" : "(original) ") + c.question + (c.note ? " — " + c.note : "")));
    list.append(li);
  });
}

$("export").onclick = () => {
  const blob = new Blob([JSON.stringify(checks, null, 2)], { type: "application/json" });
  const a = el("a"); a.href = URL.createObjectURL(blob); a.download = "brew-buddy-checks.json"; a.click();
  URL.revokeObjectURL(a.href);
};
$("clear").onclick = () => { if (checks.length && confirm("Delete all your checks in this browser?")) { checks = []; storeChecks(); } };
showChecks();

// --- measured results ------------------------------------------------------------------------
const score = p => !p || p[1] < 15 ? "–" : p[0] + "/" + p[1];  // a partly scored row would mislead
fetch("results.json").then(r => r.ok ? r.json() : []).catch(() => []).then(rows => {
  const box = $("results"); box.textContent = "";
  if (!rows.length) { box.append(el("p", "", "Not measured yet.")); return; }
  const wrap = el("div", "scroll"), t = el("table"), head = el("tr");
  ["Version", "Avg in", "Avg out", "₹ per 1,000", "Avg latency", "Hand score", "Judge"].forEach(h => head.append(el("th", "", h)));
  t.append(head);
  const order = ["baseline", "baseline_thinking", "baseline_small", "step1_retrieval", "step2_concise", "step3_routing", "step4_skip", "mine"];
  rows.sort((a, b) => order.indexOf(a.version) - order.indexOf(b.version)).forEach(r => {
    const tr = el("tr", r.version === "mine" ? "mine" : "");
    [r.label, r.avg_input_tokens, r.avg_output_tokens, "₹" + r.cost_per_1000_inr, r.avg_latency_s + " s", score(r.hand_run1), score(r.judge_by_run[0])]
      .forEach(v => tr.append(el("td", "", v)));
    t.append(tr);
  });
  wrap.append(t); box.append(wrap);
});
