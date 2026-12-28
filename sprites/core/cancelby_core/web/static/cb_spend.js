// Cancel-By demo spend re-total: Total Annual Spend Tracked and Renewing Soon ($ at risk) follow the
// browser-local Keep / Plan to cancel choices on the sample contracts (same rules as pricing/rollup.py).
"use strict";

function spendTotals(rows, currency, windowDays) {
  const t = { annual: 0, count: 0, soon: 0, soonCount: 0, cancel: 0 };
  rows.forEach((row) => {
    if (row.dataset.counted !== "1" || row.dataset.currency !== currency || row.dataset.annualCents === "") { return; }
    const annual = Number(row.dataset.annualCents);
    const choice = row.dataset.local;
    if (choice === "cancel") { t.cancel += annual; return; }
    t.annual += annual; t.count += 1;
    const days = row.dataset.days === "" ? null : Number(row.dataset.days);
    if (!choice && days !== null && days >= 0 && days <= windowDays) { t.soon += annual; t.soonCount += 1; }
  });
  return t;
}

function setSpend(box, key, text) {
  const node = box.querySelector('[data-spend="' + key + '"]');
  if (node) { node.textContent = text; }
}

function recomputeSampleSpend() {
  const box = document.querySelector('[data-spend-scope="samples"]');
  if (!box) { return; }
  const currency = box.dataset.spendCurrency;
  const t = spendTotals(Array.from(document.querySelectorAll("[data-sample]")), currency,
                        Number(box.dataset.spendWindow));
  setSpend(box, "annual", costFmt(t.annual, currency) + "/yr");
  setSpend(box, "annual-monthly", costFmt(perMonth(t.annual), currency) + "/mo");
  setSpend(box, "count", String(t.count));
  setSpend(box, "soon", costFmt(t.soon, currency) + "/yr");
  setSpend(box, "soon-monthly", costFmt(perMonth(t.soon), currency) + "/mo");
  setSpend(box, "soon-count", String(t.soonCount));
  setSpend(box, "cancel", costFmt(t.cancel, currency) + "/yr");
}
