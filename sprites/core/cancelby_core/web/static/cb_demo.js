// Cancel-By public judge demo: start a sandboxed scenario, poll its live Agent Timeline and summarize the result.
"use strict";

function renderAlerts(previews, items) {
  const alerts = document.getElementById("demo-alerts");
  const costs = {};
  (items || []).forEach((r) => { if (r.cost) { costs[r.item] = r.cost.headline; } });
  alerts.textContent = "";
  previews.forEach((a) => alerts.appendChild(el("li", "", a.item + ": deadline " + a.deadline + " (" +
    a.days_remaining + " days) · cost " + (costs[a.item] || "Cost not stated") + " · email " +
    (a.email ? "would be sent (simulated)" : "not due") + " · calendar " + a.calendar_event + " (simulated)")));
}

// KPI strip: counts derived only from the finished run's Table of Contents rows (null clears to a dash).
function renderKpis(rows) {
  const has = Array.isArray(rows);
  const list = has ? rows : [];
  const upcoming = list.filter((r) => r.date && typeof r.days_remaining === "number" && r.days_remaining >= 0);
  const urgent = upcoming.filter((r) => r.days_remaining <= 7).length;
  const proven = list.filter((r) => Array.isArray(r.proof_quotes) && r.proof_quotes.length);
  const quotes = proven.reduce((n, r) => n + r.proof_quotes.length, 0);
  say("kpi-upcoming", has ? String(upcoming.length) : "—");
  say("kpi-proof", has ? String(quotes) : "—");
  say("kpi-gaps", has ? String(list.length - proven.length) : "—");
  say("kpi-upcoming-note", !has ? "Run a scenario to see results"
    : (urgent ? urgent + " within 7 days" : "None within 7 days"));
  say("kpi-proof-note", has ? "Across " + proven.length + " of " + list.length + " documents"
    : "Exact text, character-verified");
}

// Run status shows under the Try the Live Agent buttons and again at the top of the inline results block.
function sayRun(text) {
  say("demo-status", text);
  say("demo-status-results", text);
}

// Marks the chosen scenario button and returns its visible plain-English title for the status line.
function markScenario(scenario) {
  let title = scenario;
  document.querySelectorAll("[data-scenario]").forEach((b) => {
    const chosen = b.dataset.scenario === scenario;
    b.setAttribute("aria-pressed", chosen ? "true" : "false");
    const label = b.querySelector(".seg-title");
    if (chosen && label) { title = label.textContent.trim(); }
  });
  return title;
}

// Reveals the results block under the buttons; scrolls (smoothly unless reduced motion) only if it is off-screen.
function showResults() {
  const block = document.getElementById("run-results");
  if (!block) { return; }
  block.hidden = false;
  const box = block.getBoundingClientRect();
  if (box.top >= 0 && box.top < window.innerHeight * 0.85) { return; }
  const reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  block.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "start" });
}

function hideResults() {
  const block = document.getElementById("run-results");
  if (block) { block.hidden = true; }
}

async function pollDemo(runId, after) {
  const res = await fetch("/demo/api/runs/" + encodeURIComponent(runId) + "?after=" + Number(after));
  const view = await res.json();
  const list = document.getElementById("timeline");
  view.events.forEach((ev) => renderEvent(list, ev));
  const last = view.events.length ? view.events[view.events.length - 1].seq : after;
  if (!view.done) { setTimeout(() => pollDemo(runId, last), 400); return; }
  sayRun(view.error ? "Run failed: " + view.error : "Done. " + view.note);
  renderToc(document.getElementById("demo-toc"), view.items);
  renderAlerts(view.alert_preview, view.items);
  renderKpis(view.error ? null : view.items);
}

async function startDemo(scenario) {
  document.getElementById("timeline").textContent = "";
  resetSpriteCounts();
  renderKpis(null);
  const title = markScenario(scenario);
  showResults();
  sayRun("Running " + title + "…");
  try {
    const res = await fetch("/demo/api/runs", { method: "POST", headers: { "Content-Type": "application/json" },
                                                body: JSON.stringify({ scenario: scenario }) });
    const data = await res.json();
    if (!res.ok) { throw new Error(data.detail || "failed"); }
    pollDemo(data.run_id, 0);
  } catch (err) { sayRun("Could not start: " + err.message); }
}
