// Cancel-By rendering: Agent Timeline steps and Table of Contents rows with exact verified proof quotes.
// Text only: every value goes through textContent (via el), never through an HTML sink.
"use strict";

const TIMELINE_FACTS = ["file", "method", "engine", "reason", "candidates", "verified", "rejected", "as_of",
                        "name", "note", "emails_previewed", "events_previewed", "subject", "attachments",
                        "skipped", "body", "messages"];

function renderEvent(list, ev) {
  const li = el("li", "step " + ev.status);
  li.appendChild(el("span", "title", ev.detail.title || ev.step));
  li.appendChild(el("span", "mode " + ev.mode, ev.mode));
  li.appendChild(el("span", "status", ev.status));
  const facts = [];
  TIMELINE_FACTS.forEach((k) => {
    if (ev.detail[k] !== undefined && ev.detail[k] !== null) { facts.push(k + ": " + ev.detail[k]); }
  });
  if (ev.detail.files) { facts.push("files: " + ev.detail.files.join(", ")); }
  li.appendChild(el("span", "facts", facts.join(" · ")));
  list.appendChild(li);
}

// Only quotes the server marked as verified proof are shown, exactly as extracted; rows without proof
// keep their honest uncertainty text ("Couldn't find it", confirmation needed) and show no quote.
function renderProof(quotes) {
  const box = el("div", "proof");
  box.appendChild(el("span", "proof-label", "Proof — exact quotes from the document"));
  quotes.forEach((q) => {
    const fig = el("figure", "proof-item");
    fig.appendChild(el("blockquote", "proof-quote", q.quote));
    fig.appendChild(el("figcaption", "proof-field", String(q.field || "").replace(/_/g, " ")));
    box.appendChild(fig);
  });
  return box;
}

function deadlineText(row) {
  if (!row.date) { return "No deadline selected"; }
  const days = row.days_remaining !== null && row.days_remaining !== undefined ? " (" + row.days_remaining + " days)" : "";
  return "Cancel by " + row.date + days;
}

function renderToc(list, rows) {
  list.textContent = "";
  rows.forEach((row) => {
    const li = el("li", "toc-row " + row.color);
    li.appendChild(el("strong", "", row.company));
    li.appendChild(el("span", "badge", row.color));
    li.appendChild(el("span", "decision", row.decision_label));
    li.appendChild(el("span", "uncertainty", row.uncertainty));
    li.appendChild(el("span", "deadline", deadlineText(row)));
    const quotes = Array.isArray(row.proof_quotes) ? row.proof_quotes : [];
    if (quotes.length) { li.appendChild(renderProof(quotes)); }
    list.appendChild(li);
  });
}
