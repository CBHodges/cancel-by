// Cancel-By public judge demo: start a sandboxed scenario and poll its live Agent Timeline.
"use strict";

function renderAlerts(previews) {
  const alerts = document.getElementById("demo-alerts");
  alerts.textContent = "";
  previews.forEach((a) => alerts.appendChild(el("li", "", a.item + ": deadline " + a.deadline + " (" +
    a.days_remaining + " days) · email " + (a.email ? "would be sent (simulated)" : "not due") +
    " · calendar " + a.calendar_event + " (simulated)")));
}

async function pollDemo(runId, after) {
  const res = await fetch("/demo/api/runs/" + encodeURIComponent(runId) + "?after=" + Number(after));
  const view = await res.json();
  const list = document.getElementById("timeline");
  view.events.forEach((ev) => renderEvent(list, ev));
  const last = view.events.length ? view.events[view.events.length - 1].seq : after;
  if (!view.done) { setTimeout(() => pollDemo(runId, last), 400); return; }
  say("demo-status", view.error ? "Run failed: " + view.error : "Done. " + view.note);
  renderToc(document.getElementById("demo-toc"), view.items);
  renderAlerts(view.alert_preview);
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
