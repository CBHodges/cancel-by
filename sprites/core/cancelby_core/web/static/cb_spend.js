// Cancel-By demo spend re-total: Annual Spend (Money Out), Renewing Soon ($ at risk) and Annual Revenue (Money In)
// follow the browser-local Keep / Plan to cancel choices on the sample contracts (same rules as
// pricing/rollup.py and pricing/direction_rollup.py: each direction is totaled on its own, never mixed).
"use strict";

function spendTotals(rows, currency, windowDays, direction) {
  const t = { annual: 0, count: 0, soon: 0, soonCount: 0, cancel: 0 };
  rows.forEach((row) => {
    if ((row.dataset.direction || "paying") !== (direction || "paying")) { return; }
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

function setSpend(box, key, text, attr) {
  const node = box.querySelector("[" + (attr || "data-spend") + '="' + key + '"]');
  if (node) { node.textContent = text; }
}

function recomputeSampleSpend() {
  const box = document.querySelector('[data-spend-scope="samples"]');
  if (!box) { return; }
  const currency = box.dataset.spendCurrency;
  const rows = Array.from(document.querySelectorAll("[data-sample]"));
  const t = spendTotals(rows, currency, Number(box.dataset.spendWindow), "paying");
  setSpend(box, "annual", costFmt(t.annual, currency) + "/yr");
  setSpend(box, "annual-monthly", costFmt(perMonth(t.annual), currency) + "/mo");
  setSpend(box, "count", String(t.count));
  setSpend(box, "count-word", t.count === 1 ? "contract" : "contracts");
  setSpend(box, "soon", costFmt(t.soon, currency) + "/yr");
  setSpend(box, "soon-monthly", costFmt(perMonth(t.soon), currency) + "/mo");
  setSpend(box, "soon-count", String(t.soonCount));
  setSpend(box, "soon-count-word", t.soonCount === 1 ? "contract" : "contracts");
  setSpend(box, "cancel", costFmt(t.cancel, currency) + "/yr");
  const revCurrency = box.dataset.revenueCurrency || currency;
  const r = spendTotals(rows, revCurrency, Number(box.dataset.spendWindow), "earning");
  setSpend(box, "annual", costFmt(r.annual, revCurrency) + "/yr", "data-revenue");
  setSpend(box, "annual-monthly", costFmt(perMonth(r.annual), revCurrency) + "/mo", "data-revenue");
  setSpend(box, "count", String(r.count), "data-revenue");
}
