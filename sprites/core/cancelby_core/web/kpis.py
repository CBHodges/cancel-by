"""Dashboard KPI summary: counts derived only from the Table of Contents rows already shown on the page."""

URGENT_DAYS = 7
SPRITES = ("cancelby-reader", "cancelby-core", "cancelby-notifier")


def summarize(rows):
    """Upcoming deadlines, verified proof quotes, honest gaps and urgent count; never invents numbers."""
    upcoming = [r for r in rows if r.get("date") and isinstance(r.get("days_remaining"), int)
                and r["days_remaining"] >= 0]
    return {
        "documents": len(rows),
        "upcoming": len(upcoming),
        "urgent": sum(1 for r in upcoming if r["days_remaining"] <= URGENT_DAYS),
        "proof_quotes": sum(len(r.get("proof_quotes") or []) for r in rows),
        "proven_rows": sum(1 for r in rows if r.get("proof_quotes")),
        "gaps": sum(1 for r in rows if not r.get("proof_quotes")),
        "sprites": len(SPRITES),
    }
