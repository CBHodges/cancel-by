// Cancel-By progressive enhancement entry point: wires buttons and forms to the focused modules
// cb_dom.js (helpers), cb_render.js (timeline/TOC rendering), cb_demo.js (judge demo), cb_samples.js (demo
// sample contracts), cb_cost.js / cb_spend.js (contract cost, sorting and demo spend), cb_owner.js (owner).
// All rendering uses textContent (never an HTML-parsing sink) so document text cannot inject markup.
"use strict";

document.addEventListener("DOMContentLoaded", () => {
  initSamples();
  initSortControls();
  document.querySelectorAll("[data-scenario]").forEach((b) => b.addEventListener("click", () => startDemo(b.dataset.scenario)));
  document.querySelectorAll("[data-results-hide]").forEach((b) => b.addEventListener("click", hideResults));
  // Owner controls are always <button>s; demo sample <li> rows carry data-review only for the sample filter,
  // so a bare [data-review] match would post clicks inside a sample row to /api/items/undefined/review.
  const ownerControls = "button[data-decision],button[data-review],button[data-action]";
  document.querySelectorAll(ownerControls).forEach((b) => b.addEventListener("click", () => ownerAction(b)));
  const form = document.getElementById("login-form");
  if (form) { form.addEventListener("submit", login); }
  const list = document.getElementById("timeline");
  if (list && list.dataset.source) { loadOwnerTimeline(list); }
});
