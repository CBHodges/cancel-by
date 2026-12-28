// Cancel-By contract cost: sort contract lists (soonest deadline / highest cost), render cost cells for
// scenario results and re-total demo spend after browser-local Keep / Plan to cancel choices.
// Mirrors pricing/money.py and pricing/rollup.py; amounts are integer cents. Text only, no HTML sinks.
"use strict";

const COST_SYMBOLS = { USD: "$", EUR: "€", GBP: "£" };

function costFmt(cents, currency) {
  const whole = Math.floor(cents / 100);
  const frac = cents % 100;
  const num = whole.toLocaleString("en-US") + (frac ? "." + String(frac).padStart(2, "0") : "");
  return COST_SYMBOLS[currency] ? COST_SYMBOLS[currency] + num : currency + " " + num;
}

function perMonth(annualCents) { return Math.floor((2 * annualCents + 12) / 24); }  // half-up, like Decimal

function rowNum(row, key) { return Number(row.dataset[key] || 0); }

function costOrder(a, b) {
  return rowNum(a, "costRank") - rowNum(b, "costRank") || rowNum(b, "costSort") - rowNum(a, "costSort")
    || rowNum(a, "order") - rowNum(b, "order");
}

function deadlineOrder(a, b) {
  const da = a.dataset.cancelBy || "";
  const db = b.dataset.cancelBy || "";
  if (Boolean(da) !== Boolean(db)) { return da ? -1 : 1; }
  if (da !== db) { return da < db ? -1 : 1; }
  return rowNum(a, "order") - rowNum(b, "order");
}

function sortContracts(listId, mode) {
  const list = document.getElementById(listId);
  if (!list) { return; }
  const rows = Array.from(list.children).filter((r) => r.dataset.order !== undefined);
  rows.sort(mode === "cost" ? costOrder : deadlineOrder).forEach((r) => list.appendChild(r));
  document.querySelectorAll('[data-sort-target="' + listId + '"] [data-sort]').forEach((b) => {
    b.setAttribute("aria-pressed", b.dataset.sort === mode ? "true" : "false");
  });
}

function currentSort(listId) {
  const pressed = document.querySelector('[data-sort-target="' + listId + '"] [aria-pressed="true"]');
  return pressed ? pressed.dataset.sort : "deadline";
}

function initSortControls() {
  document.querySelectorAll("[data-sort-target] [data-sort]").forEach((b) => {
    b.addEventListener("click", () => sortContracts(b.closest("[data-sort-target]").dataset.sortTarget, b.dataset.sort));
  });
}

function setCostData(node, cost, counted, order) {
  node.dataset.costRank = String(cost.sort_rank);
  node.dataset.costSort = String(cost.sort_cents);
  node.dataset.currency = cost.currency || "";
  node.dataset.annualCents = cost.annual_cents === null ? "" : String(cost.annual_cents);
  node.dataset.counted = counted ? "1" : "0";
  node.dataset.order = String(order);
}

function costNode(cost) {
  const box = el("div", "cost cost-" + cost.status);
  box.setAttribute("aria-label", "Contract cost");
  if (cost.status === "recurring") {
    box.appendChild(el("span", "cost-main num", cost.monthly_text));
    box.appendChild(el("span", "cost-main cost-annual num", cost.annual_text));
  } else if (cost.status === "one_time" || cost.status === "period_not_stated") {
    box.appendChild(el("span", "cost-main num", cost.stated_text));
  } else {
    box.appendChild(el("span", "cost-none", cost.headline));
  }
  if (cost.note && cost.status !== "not_stated") { box.appendChild(el("span", "cost-note", cost.note)); }
  return box;
}

function costEvidence(cost) {
  const box = el("div", "cost-evidence");
  box.appendChild(el("span", "cost-evidence-label", "Cost evidence — exact quote" + (cost.quotes.length > 1 ? "s" : "")));
  cost.quotes.forEach((q) => {
    const fig = el("figure", "cost-evidence-item");
    fig.appendChild(el("blockquote", "cost-quote", q.quote));
    const cap = el("figcaption", "proof-field", q.source_kind === "addendum" ? "Synthetic pricing addendum " : "");
    cap.appendChild(el("span", "src-tag", q.source));
    fig.appendChild(cap);
    box.appendChild(fig);
  });
  return box;
}
