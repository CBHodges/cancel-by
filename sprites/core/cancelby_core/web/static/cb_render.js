// Cancel-By rendering: Agent Timeline steps and Table of Contents rows with exact verified proof quotes.
// Text only: every value goes through textContent (via el), never through an HTML sink.
"use strict";

const TIMELINE_FACTS = ["file", "method", "engine", "reason", "candidates", "verified", "rejected", "as_of",
                        "name", "note", "emails_previewed", "events_previewed", "subject", "attachments",
                        "skipped", "body", "messages"];
const STEP_SPRITE = { quarantine_read: "reader", checkpoint_wipe: "reader", alert: "notifier" };

function spriteFor(step) { return STEP_SPRITE[step] || "core"; }

function countSprite(sprite) {
  const node = document.querySelector('[data-sprite-count="' + sprite + '"]');
  if (!node) { return; }
  const n = Number(node.dataset.n || 0) + 1;
  node.dataset.n = String(n);
  node.textContent = n + (n === 1 ? " step" : " steps") + " in this run";
  node.closest(".rail-node").classList.add("ran");
}

function resetSpriteCounts() {
  document.querySelectorAll("[data-sprite-count]").forEach((node) => {
    node.dataset.n = "0"; node.textContent = ""; node.closest(".rail-node").classList.remove("ran");
  });
}

function renderStepHead(ev, sprite) {
  const head = el("span", "step-head");
  head.appendChild(el("span", "title", ev.detail.title || ev.step));
  head.appendChild(el("span", "sprite-chip", "cancelby-" + sprite));
  const labels = el("span", "step-labels");
  labels.appendChild(el("span", "mode " + ev.mode, ev.mode));
  const label = (value) => String(value ?? "").trim().toLowerCase();
  if (label(ev.status) !== label(ev.mode)) {
    labels.appendChild(el("span", "status", ev.status));
  }
  head.appendChild(labels);
  return head;
}

function renderEvent(list, ev) {
  const sprite = spriteFor(ev.step);
  const li = el("li", "step " + ev.status + " sprite-" + sprite);
  li.appendChild(renderStepHead(ev, sprite));
  if (ev.step === "checkpoint_wipe" && ev.detail.restored === true) {
    li.appendChild(el("span", "checkpoint", "Clean checkpoint restored"));
  }
  const facts = [];
  TIMELINE_FACTS.forEach((k) => {
    if (ev.detail[k] !== undefined && ev.detail[k] !== null) { facts.push(k + ": " + ev.detail[k]); }
  });
  if (ev.detail.files) { facts.push("files: " + ev.detail.files.join(", ")); }
  li.appendChild(el("span", "facts", facts.join(" · ")));
  list.appendChild(li);
  countSprite(sprite);
}

// Only quotes the server marked as verified proof are shown, exactly as extracted; rows without proof
// keep their honest uncertainty text ("Couldn't find it", confirmation needed) and show no quote.
// The counting-policy line is a rule of the synthetic samples, not a contract sentence, so it is not shown.
const HIDDEN_PROOF_FIELDS = ["counting_policy", "counting policy"];

function shownQuotes(row) {
  const quotes = Array.isArray(row.proof_quotes) ? row.proof_quotes : [];
  return quotes.filter((q) => !HIDDEN_PROOF_FIELDS.includes(String(q.field || "")));
}

// Demo run rows say "Proven" where the engine's evidence check says "Verified" (same meaning, plainer word).
function demoStatusText(text) { return text === "Verified" ? "Proven" : text; }

function renderProof(quotes, source) {
  const box = el("div", "proof");
  const label = el("span", "proof-label", "Proof — exact quotes from the document");
  if (source) { label.appendChild(el("span", "src-tag", source)); }
  box.appendChild(label);
  quotes.forEach((q) => {
    const fig = el("figure", "proof-item");
    fig.appendChild(el("blockquote", "proof-quote", q.quote));
    fig.appendChild(el("figcaption", "proof-field", String(q.field || "").replace(/_/g, " ")));
    box.appendChild(fig);
  });
  return box;
}

function urgency(days) {
  if (days === null || days === undefined) { return "none"; }
  if (days < 0) { return "past"; }
  if (days <= 7) { return "urgent"; }
  return days <= 30 ? "soon" : "later";
}

function daysText(days) {
  if (days < 0) { return days === -1 ? "1 day ago" : -days + " days ago"; }
  if (days === 0) { return "today"; }
  return days === 1 ? "1 day left" : days + " days left";
}

function deadlineNode(row) {
  const days = row.days_remaining;
  const box = el("div", "deadline due-" + urgency(days));
  if (!row.date) { box.appendChild(el("span", "due-none", "No deadline selected")); return box; }
  box.appendChild(el("span", "due-date num", "Cancel by " + row.date));
  if (days !== null && days !== undefined) { box.appendChild(el("span", "due-days num", daysText(days))); }
  return box;
}

function directionBadge(row) {
  const badge = el("span", "dir-badge dir-" + row.direction, row.direction_short);
  badge.title = row.direction_reason || "";
  return badge;
}

function tocRow(row, quotes, order) {
  const li = el("li", "toc-row has-cost " + row.color);
  li.dataset.cancelBy = row.date || "";
  if (row.cost) { setCostData(li, row.cost, row.cost_counted, order); } else { li.dataset.order = String(order); }
  const main = el("div", "toc-main");
  main.appendChild(el("strong", "toc-company", row.company));
  const meta = el("span", "toc-meta");
  if (row.direction) { meta.appendChild(directionBadge(row)); li.dataset.direction = row.direction; }
  if (row.source_fixture) { meta.appendChild(el("span", "src-tag", row.source_fixture)); }
  meta.appendChild(el("span", "decision", row.decision_label));
  main.appendChild(meta);
  const status = el("div", "toc-status");
  const badge = el("span", "badge badge-" + row.color, row.color === "green" ? "Verified" : "Open");
  badge.setAttribute("aria-label", "Status " + row.color);
  status.appendChild(badge);
  const check = demoStatusText(row.uncertainty);
  status.appendChild(el("span", "uncertainty " + (quotes.length ? "is-proven" : "is-gap"), check));
  [main, status].forEach((node) => li.appendChild(node));
  if (row.cost) { li.appendChild(costNode(row.cost)); }
  li.appendChild(deadlineNode(row));
  if (row.cost && row.cost.quotes.length) { li.appendChild(costEvidence(row.cost)); }
  return li;
}

function renderToc(list, rows) {
  list.textContent = "";
  rows.forEach((row, index) => {
    const quotes = shownQuotes(row);
    const li = tocRow(row, quotes, index);
    if (quotes.length) { li.appendChild(renderProof(quotes, row.source_fixture)); }
    list.appendChild(li);
  });
  if (list.id) { sortContracts(list.id, currentSort(list.id)); }
}
