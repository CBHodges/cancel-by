"""Split spend rollup: Money Out (paying) and Money In (earning) are totaled separately and never mixed.

Annual Spend (Money Out) and Renewing Soon ($ at risk) cover paying contracts only; Annual Revenue (Money In)
covers earning contracts only; No Cost / Neutral contracts enter neither. Each side keeps every rollup.py
honesty rule (Plan to cancel excluded, one-time separate, currencies never mixed, cost_key counted once).
Rows without a direction are treated as paying, so older callers keep their totals.
"""

from . import rollup
from .direction import EARNING, NEUTRAL, PAYING


def direction_of(row):
    """Effective direction of a row (paying when the row predates direction tagging)."""
    return row.get("direction") or PAYING


def split(rows, window=rollup.WINDOW_DAYS):
    """Money Out metrics at the top level (as rollup.summarize) plus a `revenue` block for Money In."""
    paying = [r for r in rows if direction_of(r) == PAYING]
    earning = [r for r in rows if direction_of(r) == EARNING]
    out = rollup.summarize(paying, window)
    revenue = rollup.summarize(earning, window)
    revenue["customers"] = len(earning)
    out.update(unpriced=sum(1 for r in rows if r["cost"]["status"] not in rollup.TOTALED), rows=len(rows),
               paying_contracts=len(paying), neutral=sum(1 for r in rows if direction_of(r) == NEUTRAL),
               revenue=revenue)
    return out
