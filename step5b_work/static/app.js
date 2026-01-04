const chatEl = document.getElementById("chat");
const msgEl = document.getElementById("msg");
const sendEl = document.getElementById("send");
const replyEl = document.getElementById("reply");
const cardsEl = document.getElementById("cards");
const jsonEl = document.getElementById("json");
const chipsEl = document.getElementById("chips");
const debugEl = document.getElementById("debug");
const downloadEl = document.getElementById("download");
const clearLogEl = document.getElementById("clearlog");

const session_id = localStorage.getItem("cookkit_session_id") || crypto.randomUUID();
localStorage.setItem("cookkit_session_id", session_id);

function addMsg(who, text) {
  const div = document.createElement("div");
  div.className = "msg";
  div.innerHTML = `<span class="${who === "You" ? "me" : "bot"}">${who}:</span> ${escapeHtml(text)}`;
  chatEl.appendChild(div);
  chatEl.scrollTop = chatEl.scrollHeight;
}

function escapeHtml(str) {
  return (str || "").replace(/[&<>"']/g, (m) => ({
    "&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#039;"
  }[m]));
}

function renderCards(cards) {
  cardsEl.innerHTML = "";
  (cards || []).forEach(c => {
    const d = document.createElement("div");
    d.className = "card";
    d.innerHTML = `
      <div><b>${escapeHtml(c.name || "")}</b></div>
      <div class="small">ID: ${escapeHtml(String(c.id || ""))}</div>
      <div class="small">Veg: ${c.is_veg ? "Yes" : "No"} | Cook: ${c.cook_time_mins ?? "-"} mins</div>
      <div class="small">Tags: ${(c.tags || []).map(t=>escapeHtml(t)).join(", ")}</div>
    `;
    cardsEl.appendChild(d);
  });
}

function renderChips(list) {
  chipsEl.innerHTML = "";
  (list || []).forEach(t => {
    const b = document.createElement("div");
    b.className = "chip";
    b.textContent = t;
    b.onclick = () => {
      msgEl.value = t;
      msgEl.focus();
    };
    chipsEl.appendChild(b);
  });
}

async function send() {
  const text = msgEl.value.trim();
  if (!text) return;

  addMsg("You", text);
  msgEl.value = "";

  const payload = { session_id, message: text, debug: debugEl.checked };

  let out = {};
  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    const text = await res.text();
    try {
      out = JSON.parse(text);
    } catch (e) {
      out = { error: 'non_json_response', status: res.status, body_snippet: (text || '').slice(0, 500) };
    }
  } catch (e) {
    out = { error: String(e) };
  }

  const fr = out.final_reply || "(no reply)";
  addMsg("Cook-Kit", fr);
  replyEl.textContent = fr;

  renderCards(out.dish_cards || []);
  renderChips(out.faq_suggestions || []);

  jsonEl.textContent = JSON.stringify(out, null, 2);
}

sendEl.onclick = send;

async function downloadLog() {
  let data = {};
  try {
    const res = await fetch("/api/debug/export", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id })
    });
    data = await res.json();
  } catch (e) {
    data = { error: String(e) };
  }

  const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
  const a = document.createElement("a");
  const ts = new Date().toISOString().replace(/[:.]/g, "-");
  a.href = URL.createObjectURL(blob);
  a.download = `cookkit_phase0_debuglog_${ts}.json`;
  a.click();
  URL.revokeObjectURL(a.href);
}

async function clearLog() {
  try {
    await fetch("/api/debug/clear", { method: "POST" });
    alert("Debug log cleared.");
  } catch (e) {
    alert("Could not clear log: " + String(e));
  }
}

if (downloadEl) downloadEl.onclick = downloadLog;
if (clearLogEl) clearLogEl.onclick = clearLog;
msgEl.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) send();
});