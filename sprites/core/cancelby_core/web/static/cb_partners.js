// Cancel-By partner features: Ask Your Contracts (Pinecone), voice notes and the spoken briefing (Deepgram).
// All rendering uses textContent (never an HTML-parsing sink) so contract text cannot inject markup.
"use strict";

const LIVE_MODES = ["live_pinecone", "live_deepgram"];

function setPartnerBadge(id, mode) {
  const badge = document.getElementById(id);
  if (!badge || !mode) { return; }
  const live = LIVE_MODES.indexOf(mode) !== -1;
  badge.textContent = live ? badge.dataset.liveLabel : "Local Fallback";
  badge.className = "chip " + (live ? "chip-emerald" : "chip-slate");
}

function matchNode(match) {
  const li = el("li", "ask-match");
  const head = el("p", "ask-match-head");
  head.appendChild(el("strong", "", match.vendor || "Unknown vendor"));
  head.appendChild(el("span", "chip chip-slate", match.cancel_by ? "Cancel by " + match.cancel_by : "No proven date"));
  if (match.renewal_date) { head.appendChild(el("span", "chip chip-slate", "Renews " + match.renewal_date)); }
  li.appendChild(head);
  if (match.quote) { li.appendChild(el("blockquote", "ask-quote", "“" + match.quote + "”")); }
  const meta = [match.status, match.item_id, "score " + Number(match.score || 0).toFixed(2)].filter(Boolean);
  li.appendChild(el("p", "ask-meta", meta.join(" · ")));
  return li;
}

function renderAsk(data) {
  say("ask-answer", data.answer || "");
  setPartnerBadge("ask-badge", data.mode);
  const list = document.getElementById("ask-results");
  list.textContent = "";
  (data.matches || []).forEach((m) => list.appendChild(matchNode(m)));
}

async function askContracts(question) {
  const card = document.getElementById("ask");
  const text = (question || "").trim();
  if (!card) { return; }
  if (!text) { say("ask-answer", "Type a question first."); return; }
  say("ask-answer", "Searching your contracts…");
  try {
    renderAsk(await post(card.dataset.askUrl, { question: text, top_k: 5 }));
  } catch (err) { say("ask-answer", "Could not answer: " + err.message); }
}

function showVoiceResult(data) {
  const quote = document.getElementById("voice-transcript");
  quote.textContent = "“" + data.transcript + "”";
  quote.hidden = false;
  const item = data.item;
  const line = document.getElementById("voice-deadline");
  line.textContent = item ? (item.company + ": " + (item.date ? "cancel by " + item.date : "no proven cancel-by date yet") +
                             " · " + (item.uncertainty || "")) : "Transcript saved; no subscription item was created.";
  line.hidden = false;
  setPartnerBadge("voice-badge", data.mode);
}

async function uploadVoice() {
  const input = document.getElementById("voice-file");
  const file = input && input.files[0];
  if (!file) { say("voice-status", "Choose an audio file first."); return; }
  const form = new FormData();
  form.append("file", file, file.name);
  say("voice-status", "Transcribing and proving the deadline…");
  const res = await fetch("/api/voice/upload", { method: "POST", credentials: "same-origin",
                                                 headers: { "X-CSRF-Token": csrf() }, body: form });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) { say("voice-status", "Upload failed: " + (data.detail || ("HTTP " + res.status))); return; }
  say("voice-status", "Voice note added. Reload to see it in your deadlines.");
  showVoiceResult(data);
}

async function playBriefing(button) {
  const box = button.closest(".briefing");
  const audio = document.getElementById("briefing-audio");
  say("briefing-status", "Preparing your briefing…");
  const res = await fetch(box.dataset.briefingUrl, { credentials: "same-origin" });
  if (!res.ok) { say("briefing-status", "Briefing unavailable (HTTP " + res.status + ")."); return; }
  const mode = res.headers.get("X-CancelBy-Audio-Mode");
  setPartnerBadge("voice-badge", mode);
  if (audio.dataset.objectUrl) { URL.revokeObjectURL(audio.dataset.objectUrl); }
  audio.dataset.objectUrl = URL.createObjectURL(await res.blob());
  audio.src = audio.dataset.objectUrl;
  say("briefing-status", mode === "live_deepgram" ? "Playing your briefing."
    : "Local fallback: a short silent clip plays until the Deepgram connector is attached.");
  audio.play().catch(() => {});
}

async function partnerAction(button) {
  try {
    if (button.dataset.partner === "voice-upload") { await uploadVoice(); }
    else if (button.dataset.partner === "briefing") { await playBriefing(button); }
  } catch (err) { say(button.dataset.partner === "briefing" ? "briefing-status" : "voice-status", err.message); }
}

document.addEventListener("DOMContentLoaded", () => {
  const form = document.getElementById("ask-form");
  const input = document.getElementById("ask-q");
  if (form) { form.addEventListener("submit", (ev) => { ev.preventDefault(); askContracts(input.value); }); }
  document.querySelectorAll("[data-ask-example]").forEach((b) => b.addEventListener("click", () => {
    input.value = b.dataset.askExample;
    askContracts(input.value);
  }));
  document.querySelectorAll("[data-partner]").forEach((b) => b.addEventListener("click", () => partnerAction(b)));
});
