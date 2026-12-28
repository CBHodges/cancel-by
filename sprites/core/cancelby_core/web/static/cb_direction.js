// Cancel-By money direction: filter contract lists by Money Out / Money In, and (owner only) flip a contract's
// direction with POST /api/items/{id}/direction plus the CSRF header, then repaint badges and the split totals.
// Rendering uses textContent and dataset only (never an HTML-parsing sink).
"use strict";

const DIR_SHORT = { paying: "Money Out", earning: "Money In", neutral: "No Cost" };

function filterDirection(listId, value) {
  const list = document.getElementById(listId);
  if (!list) { return; }
  Array.from(list.children).forEach((row) => {
    if (row.dataset.direction === undefined) { return; }
    row.classList.toggle("dir-hidden", value !== "all" && row.dataset.direction !== value);
  });
  document.querySelectorAll('[data-direction-target="' + listId + '"] [data-direction-filter]').forEach((b) => {
    b.setAttribute("aria-pressed", b.dataset.directionFilter === value ? "true" : "false");
  });
}

function currentDirectionFilter(listId) {
  const pressed = document.querySelector('[data-direction-target="' + listId + '"] [aria-pressed="true"]');
  return pressed ? pressed.dataset.directionFilter : "all";
}

function paintBadge(badge, data) {
  badge.className = "dir-badge dir-" + data.direction;
  badge.textContent = DIR_SHORT[data.direction] || data.direction_short;
  badge.title = data.direction_reason || "";
  badge.setAttribute("aria-label", "Money direction: " + data.direction_label);
}

function paintToggle(group, data) {
  group.querySelectorAll("[data-direction-set]").forEach((b) => {
    if (b.dataset.directionSet === "auto") { b.hidden = data.direction_source !== "override"; return; }
    b.setAttribute("aria-pressed", b.dataset.directionSet === data.direction ? "true" : "false");
  });
}

function paintHost(group, data) {
  const host = group.closest("[data-direction]");
  if (!host) { return; }
  host.dataset.direction = data.direction;
  host.querySelectorAll("[data-direction-badge]").forEach((badge) => paintBadge(badge, data));
  host.querySelectorAll("[data-direction-reason]").forEach((n) => {
    n.textContent = data.direction_label + " · " + data.direction_reason;
  });
  const list = host.parentElement;
  if (list && list.id && list.tagName === "UL") { filterDirection(list.id, currentDirectionFilter(list.id)); }
}

function setText(box, attr, key, text) {
  const node = box.querySelector("[" + attr + '="' + key + '"]');
  if (node) { node.textContent = text; }
}

function paintSummary(s) {
  const box = document.querySelector('[data-spend-scope="owner"]');
  if (!box || !s) { return; }
  const plural = (n) => (n === 1 ? "contract" : "contracts");
  [["annual", s.annual_text], ["annual-monthly", s.annual_monthly_text], ["count", String(s.count)],
   ["count-word", plural(s.count)], ["soon", s.soon_text], ["soon-monthly", s.soon_monthly_text],
   ["soon-count", String(s.soon_count)], ["soon-count-word", plural(s.soon_count)], ["cancel", s.cancel_text],
   ["unpriced", String(s.unpriced)], ["neutral", String(s.neutral)], ["one-time", s.one_time_text]]
    .forEach((pair) => setText(box, "data-spend", pair[0], pair[1]));
  const r = s.revenue;
  [["annual", r.annual_text], ["annual-monthly", r.annual_monthly_text], ["count", String(r.count)],
   ["customers", String(r.customers)], ["one-time", r.one_time_text]]
    .forEach((pair) => setText(box, "data-revenue", pair[0], pair[1]));
}

async function flipDirection(button) {
  const group = button.closest("[data-direction-item]");
  const status = group.dataset.directionStatus || "owner-status";
  const buttons = group.querySelectorAll("[data-direction-set]");
  buttons.forEach((b) => { b.disabled = true; });
  try {
    const data = await send("POST", "/api/items/" + encodeURIComponent(group.dataset.directionItem) + "/direction",
                            { direction: button.dataset.directionSet });
    paintToggle(group, data);
    paintHost(group, data);
    paintSummary(data.summary);
    say(status, "Marked as " + data.direction_label + (data.direction_source === "auto" ? " (auto-detected)." : "."));
  } catch (err) {
    say(status, "Could not change money direction: " + err.message);
  } finally {
    buttons.forEach((b) => { b.disabled = false; });
  }
}

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[data-direction-target] [data-direction-filter]").forEach((b) => {
    b.addEventListener("click", () => filterDirection(b.closest("[data-direction-target]").dataset.directionTarget,
                                                      b.dataset.directionFilter));
  });
  document.querySelectorAll("[data-direction-item] [data-direction-set]").forEach((b) => {
    b.addEventListener("click", () => flipDirection(b));
  });
});
