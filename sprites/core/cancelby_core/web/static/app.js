// Cancel-By progressive enhancement: live Agent Timeline, judge demo, decisions, review, uploads.
// All rendering uses textContent (never innerHTML) so document text cannot inject markup.
"use strict";

function csrf() {
  const meta = document.querySelector('meta[name="csrf-token"]');
  return meta ? meta.content : "";
}

function say(id, text) {
  const el = document.getElementById(id);
  if (el) { el.textContent = text; }
}

async function post(url, body, headers) {
  const init = { method: "POST", credentials: "same-origin",
                 headers: Object.assign({ "X-CSRF-Token": csrf() }, headers || {}) };
  if (body instanceof ArrayBuffer) { init.body = body; }
  else if (body !== undefined) { init.body = JSON.stringify(body); init.headers["Content-Type"] = "application/json"; }
  const res = await fetch(url, init);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) { throw new Error(data.detail || ("HTTP " + res.status)); }
  return data;
}

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) { node.className = cls; }
  if (text !== undefined) { node.textContent = text; }
  return node;
}

function renderEvent(list, ev) {
  const li = el("li", "step " + ev.status);
  li.appendChild(el("span", "title", ev.detail.title || ev.step));
  li.appendChild(el("span", "mode " + ev.mode, ev.mode));
  li.appendChild(el("span", "status", ev.status));
  const facts = [];
  ["file", "method", "engine", "reason", "candidates", "verified", "rejected", "as_of", "name", "note",
   "emails_previewed", "events_previewed"].forEach((k) => {
    if (ev.detail[k] !== undefined && ev.detail[k] !== null) { facts.push(k + ": " + ev.detail[k]); }
  });
  if (ev.detail.files) { facts.push("files: " + ev.detail.files.join(", ")); }
  li.appendChild(el("span", "facts", facts.join(" · ")));
  list.appendChild(li);
}

function renderToc(list, rows) {
  list.textContent = "";
  rows.forEach((row) => {
    const li = el("li", "toc-row " + row.color);
    li.appendChild(el("strong", "", row.company));
    li.appendChild(el("span", "badge", row.color));
    li.appendChild(el("span", "decision", row.decision_label));
    li.appendChild(el("span", "uncertainty", row.uncertainty));
    li.appendChild(el("span", "deadline", row.date ? "Cancel by " + row.date +
      (row.days_remaining !== null && row.days_remaining !== undefined ? " (" + row.days_remaining + " days)" : "")
      : "No deadline selected"));
    list.appendChild(li);
  });
}

async function pollDemo(runId, after) {
  const res = await fetch("/demo/api/runs/" + encodeURIComponent(runId) + "?after=" + after);
  const view = await res.json();
  const list = document.getElementById("timeline");
  view.events.forEach((ev) => renderEvent(list, ev));
  const last = view.events.length ? view.events[view.events.length - 1].seq : after;
  if (!view.done) { setTimeout(() => pollDemo(runId, last), 400); return; }
  say("demo-status", view.error ? "Run failed: " + view.error : "Done. " + view.note);
  renderToc(document.getElementById("demo-toc"), view.items);
  const alerts = document.getElementById("demo-alerts");
  alerts.textContent = "";
  view.alert_preview.forEach((a) => alerts.appendChild(el("li", "", a.item + ": deadline " + a.deadline + " (" +
    a.days_remaining + " days) · email " + (a.email ? "would be sent (simulated)" : "not due") +
    " · calendar " + a.calendar_event + " (simulated)")));
}

async function startDemo(scenario) {
  document.getElementById("timeline").textContent = "";
  say("demo-status", "Running " + scenario + "…");
  try {
    const res = await fetch("/demo/api/runs", { method: "POST", headers: { "Content-Type": "application/json" },
                                                body: JSON.stringify({ scenario: scenario }) });
    const data = await res.json();
    if (!res.ok) { throw new Error(data.detail || "failed"); }
    pollDemo(data.run_id, 0);
  } catch (err) { say("demo-status", "Could not start: " + err.message); }
}

async function loadOwnerTimeline(list) {
  const res = await fetch(list.dataset.source, { credentials: "same-origin" });
  if (!res.ok) { return; }
  const data = await res.json();
  list.textContent = "";
  data.events.forEach((ev) => renderEvent(list, ev));
}

async function ownerAction(target) {
  try {
    if (target.dataset.decision) {
      const group = target.parentElement;
      await post("/api/items/" + group.dataset.item + "/decision",
                 { decision: target.dataset.decision, expected_version: Number(group.dataset.version) });
    } else if (target.dataset.review) {
      await post("/api/items/" + target.dataset.item + "/review",
                 { artifact_sha256: target.dataset.sha, confirm: target.dataset.review === "confirm" });
    } else if (target.dataset.action === "user-value") {
      await post("/api/items/" + target.dataset.item + "/user-values",
                 { field: document.getElementById("uv-field").value, value: document.getElementById("uv-value").value });
    } else if (target.dataset.action === "box-sync") {
      say("owner-status", "Agent running…"); await post("/api/box/sync");
    } else if (target.dataset.action === "upload") {
      const file = document.getElementById("upload-file").files[0];
      if (!file) { say("owner-status", "Choose a file first."); return; }
      await post("/api/uploads", await file.arrayBuffer(), { "X-Filename": file.name });
    } else if (target.dataset.action === "logout") {
      await post("/api/logout"); window.location.assign("/login"); return;
    } else { return; }
    window.location.reload();
  } catch (err) { say("owner-status", err.message); }
}

async function login(event) {
  event.preventDefault();
  try {
    await post("/api/login", { password: document.getElementById("password").value });
    window.location.assign("/");
  } catch (err) { say("login-status", err.message); }
}

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[data-scenario]").forEach((b) => b.addEventListener("click", () => startDemo(b.dataset.scenario)));
  document.querySelectorAll("[data-decision],[data-review],[data-action]").forEach((b) => b.addEventListener("click", () => ownerAction(b)));
  const form = document.getElementById("login-form");
  if (form) { form.addEventListener("submit", login); }
  const list = document.getElementById("timeline");
  if (list && list.dataset.source) { loadOwnerTimeline(list); }
});
