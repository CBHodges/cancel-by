"""Judge-demo sample rows: Table of Contents rows joined with renewal, notice, cost and proof fields for display."""

from ..pricing import direction, direction_rollup
from ..pricing.summary import summarize as no_cost

UNITS = {"calendar_days": "calendar day", "calendar_months": "calendar month", "weekdays": "weekday",
         "business_days": "business day"}
PROVEN = ("calculated", "explicit")
# Shown proof is limited to contract sentences; the synthetic samples' counting-policy line is a rule for the
# demo, not a contract term, so it is kept in the stored proof but not displayed (or counted) on the demo.
HIDDEN_PROOF_FIELDS = ("counting_policy",)


def _unconfirmed(text, fields):
    return f"{text} (OCR, unconfirmed)" if fields.get("method") in ("ocr", "mixed") else text


def notice_text(fields, toc):
    """Human notice window, fixed cutoff, or an honest note when the document does not state one."""
    if toc.get("deadline") == "not_applicable" or fields.get("auto_renewal") is False:
        return "Not applicable: does not auto-renew"
    if toc.get("deadline") == "explicit" and fields.get("original_time"):
        return f"Fixed cutoff {toc.get('date')} {fields['original_time']} {fields.get('original_zone') or ''}".strip()
    value, unit = fields.get("notice_value"), fields.get("notice_unit")
    if value is None or unit is None:
        return "Not stated in the document"
    word = UNITS.get(unit, unit.replace("_", " ").rstrip("s"))
    return _unconfirmed(f"{value} {word}{'' if value == 1 else 's'} before renewal", fields)


def renewal_text(fields, toc):
    """Renewal date as the document states it, flagged when disputed, unconfirmed (OCR) or not applicable."""
    if toc.get("deadline") == "not_applicable":
        end = fields.get("contract_end_date") or fields.get("expiration")
        return f"None: contract ends {end}" if end else "None: does not renew"
    date = fields.get("renewal_date")
    if not date:
        return "Not proven"
    if fields.get("conflict_with"):
        return f"{date} (disputed by {fields['conflict_with']})"
    return _unconfirmed(date, fields)


_CYCLE_WORDS = {"annual": "annually", "yearly": "annually", "monthly": "monthly", "weekly": "weekly"}


def renews_text(fields, toc):
    """Renewal behaviour (auto-renewing cycle, trial conversion, non-renewing or unknown)."""
    auto, cycle = fields.get("auto_renewal"), fields.get("billing_cycle")
    if auto is False or toc.get("deadline") == "not_applicable":
        return "Does not auto-renew"
    if auto is True:
        return f"Auto-renews {_CYCLE_WORDS.get(cycle, cycle)}" if cycle else "Auto-renews"
    if fields.get("auto_conversion"):
        return "Trial converts to paid (assumed; verify)"
    return "Not confirmed"


def flag_text(fields):
    """Extra honesty note for hostile or unconfirmed documents ("" when none)."""
    if fields.get("injection_indicator"):
        return "Hostile instructions in this invoice were detected and ignored; no deadline was taken from it."
    if fields.get("review_required"):
        return "Scanned terms were read offline by OCR and need your confirmation against the page image."
    return ""


def _urgency(days):
    if days is None:
        return "none"
    if days < 0:
        return "past"
    return "urgent" if days <= 7 else ("soon" if days <= 30 else "later")


def _days_text(days):
    if days is None:
        return ""
    if days < 0:
        return f"{-days} day{'' if days == -1 else 's'} ago"
    return "today" if days == 0 else f"{days} day{'' if days == 1 else 's'} left"


def _direction(toc):
    """Direction fields carried by the row, or the conservative default for its cost (display-only)."""
    if toc.get("direction") in direction.VALUES:
        return {k: v for k, v in toc.items() if k.startswith("direction")}
    auto = direction.detect("", (toc.get("cost") or no_cost([]))["status"])
    return direction.view(auto["direction"], "auto", auto["reason"])


def _identity(toc, source):
    return {"key": source.split("_", 1)[0] or toc["item"], "company": toc.get("company") or "Unknown company",
            "source": source, "status": toc.get("uncertainty") or ""}


def _checks(toc, fields, days, proven):
    return {"ocr": fields.get("method") in ("ocr", "mixed") or toc.get("evidence") == "unchecked",
            "upcoming": days is not None and days >= 0,
            "review": not proven and toc.get("deadline") != "not_applicable"}


def _decision_cost(toc):
    return {"decision": toc.get("decision") or "not_decided", "cost": toc.get("cost") or no_cost([]),
            "cost_key": toc.get("cost_key") or toc["item"], "cost_counted": bool(toc.get("cost_counted"))}


def row(toc, fields):
    """One display row: proven vs open is decided by the engine's evidence and deadline status only."""
    days = toc.get("days_remaining") if toc.get("date") else None
    proven = toc.get("evidence") == "verified" and toc.get("deadline") in PROVEN
    quotes = [q for q in toc.get("proof_quotes") or [] if q.get("quote") and q.get("field") not in HIDDEN_PROOF_FIELDS]
    source = toc.get("source_fixture") or ""
    return {**_identity(toc, source), "proven": proven,
            "decision_label": toc.get("decision_label") or "", "cancel_by": toc.get("date"),
            "days_remaining": days, "days_text": _days_text(days), "urgency": _urgency(days),
            "renewal": renewal_text(fields, toc), "notice": notice_text(fields, toc),
            "renews": renews_text(fields, toc), "flag": flag_text(fields), **_checks(toc, fields, days, proven),
            "quotes": [{"field": str(q.get("field") or "").replace("_", " "), "quote": q["quote"]} for q in quotes],
            **_decision_cost(toc), **_direction(toc)}


def build(toc_rows, fields_by_item):
    """Display rows sorted by cancel-by date (soonest first); rows without a deadline follow."""
    rows = [row(t, fields_by_item.get(t["item"], {})) for t in toc_rows]
    return sorted(rows, key=lambda r: (r["cancel_by"] is None, r["cancel_by"] or "", r["source"]))


def summary(rows):
    """Counts shown above the sample list."""
    upcoming = [r for r in rows if r["upcoming"]]
    return {"total": len(rows), "upcoming": len(upcoming), "review": sum(1 for r in rows if r["review"]),
            "proven": sum(1 for r in rows if r["proven"]), "quotes": sum(len(r["quotes"]) for r in rows),
            "next": upcoming[0] if upcoming else None, "spend": direction_rollup.split(rows)}
