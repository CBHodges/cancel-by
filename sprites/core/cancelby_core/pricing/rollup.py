"""Spend rollups over contract rows, plus cost and deadline sort orders.

Total Annual Spend Tracked: annual equivalent of every stated recurring price, excluding contracts marked
Plan to cancel. Renewing Soon ($ at risk): the part of that spend whose cancel-by date falls within the
next WINDOW_DAYS days and that has no Keep or Plan to cancel decision yet. One-time costs are summed
separately and never enter recurring totals. Currencies are never mixed or converted: totals are shown
for one primary currency (USD when present) and any other currency is reported on its own line.
"""

from . import money

WINDOW_DAYS = 30
TOTALED = ("recurring", "one_time")


def mark_counted(rows):
    """Count each subscription once: the first priced row of a cost_key group carries its price."""
    groups = {}
    for row in rows:
        row["cost_counted"] = False
        if row["cost"]["status"] in TOTALED:
            groups.setdefault(row.get("cost_key") or row.get("item"), []).append(row)
    for members in groups.values():
        values = {(m["cost"]["currency"], m["cost"]["annual_cents"], m["cost"]["one_time_cents"]) for m in members}
        if len(values) == 1:
            members[0]["cost_counted"] = True
    return rows


def _zero():
    return {"annual": 0, "count": 0, "soon": 0, "soon_count": 0, "cancel": 0, "cancel_count": 0, "one_time": 0,
            "one_time_count": 0}


def is_soon(row, window=WINDOW_DAYS):
    """Cancel-by date within the window and still undecided (Keep and Plan to cancel are excluded)."""
    days = row.get("days_remaining")
    return (isinstance(days, int) and not isinstance(days, bool) and 0 <= days <= window
            and (row.get("decision") or "not_decided") == "not_decided")


def _add(totals, row, window):
    cost, decision = row["cost"], row.get("decision") or "not_decided"
    if cost["annual_cents"] is not None:
        prefix = "cancel" if decision == "plan_to_cancel" else "annual"
        totals[prefix] += cost["annual_cents"]
        totals["cancel_count" if prefix == "cancel" else "count"] += 1
        if prefix == "annual" and is_soon(row, window):
            totals["soon"] += cost["annual_cents"]
            totals["soon_count"] += 1
    if cost["one_time_cents"] is not None:
        totals["one_time"] += cost["one_time_cents"]
        totals["one_time_count"] += 1


def _texts(totals, currency):
    out = dict(totals)
    for key in ("annual", "soon", "cancel"):
        out[f"{key}_text"] = money.fmt_period(totals[key], currency, "annual")
        out[f"{key}_monthly_text"] = money.fmt_period(money.divide_cents(totals[key], 12), currency, "monthly")
    out["one_time_text"] = money.fmt(totals["one_time"], currency)
    return out


def summarize(rows, window=WINDOW_DAYS):
    """Spend metrics for rows that already carry cost, cost_counted, decision and days_remaining."""
    per, unpriced = {}, 0
    for row in rows:
        if row["cost"]["status"] not in TOTALED:
            unpriced += 1
        elif row.get("cost_counted"):
            _add(per.setdefault(row["cost"]["currency"], _zero()), row, window)
    primary = "USD" if "USD" in per or not per else sorted(per)[0]
    others = [{"currency": c, **_texts(t, c)} for c, t in sorted(per.items()) if c != primary]
    return {"currency": primary, **_texts(per.get(primary, _zero()), primary), "window_days": window,
            "unpriced": unpriced, "rows": len(rows), "others": others}


def sort_rows(rows, mode="deadline"):
    """New list: soonest cancel-by first, or highest annual cost first (unpriced last); sets each row order."""
    indexed = list(enumerate(rows))
    if mode == "cost":
        indexed.sort(key=lambda p: (p[1]["cost"]["sort_rank"], -p[1]["cost"]["sort_cents"], p[0]))
    else:
        indexed.sort(key=lambda p: (not _date(p[1]), _date(p[1]) or "", p[0]))
    ordered = [row for _, row in indexed]
    for position, row in enumerate(ordered):
        row["order"] = position
    return ordered


def _date(row):
    return row.get("date") or row.get("cancel_by")
