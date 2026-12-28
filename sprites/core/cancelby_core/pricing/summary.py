"""One contract's cost view from its price candidates: honest status, cents equivalents and display text.

Statuses: recurring (monthly/annual/quarterly price), one_time, period_not_stated, not_stated, conflicting
(different prices or currencies; never totaled) and needs_confirmation (price read by OCR, not yet confirmed).
"""

from . import money

LABEL_NOT_STATED = "Cost not stated"
NOTES = {
    "one_time": "One-time cost · not recurring spend",
    "period_not_stated": "Billing period not stated · not totaled",
    "period_unclear": "Billing period unclear · not totaled",
    "per_unit": "Price per user/unit · total not stated",
    "not_stated": "No price appears in the document text",
    "conflicting": "Different prices or currencies are stated · not totaled",
    "needs_confirmation": "Price was read from a scan · confirm the scanned terms first",
}
RANKS = {"recurring": 0, "one_time": 2}


def _quote(c):
    return {"quote": c["quote"], "source": c["source"], "source_kind": c["source_kind"], "start": c["start"],
            "end": c["end"], "utf16_start": c["utf16_start"], "utf16_end": c["utf16_end"]}


def _base(status, quotes=()):
    return {"status": status, "currency": None, "amount_cents": None, "period": None, "monthly_cents": None,
            "annual_cents": None, "one_time_cents": None, "headline": LABEL_NOT_STATED, "monthly_text": "",
            "annual_text": "", "stated_text": "", "one_time_text": "", "note": NOTES.get(status, ""),
            "quotes": [_quote(c) for c in quotes], "sort_rank": 3, "sort_cents": 0}


def _is_conflict(usable, recurring, one_time, loose):
    if any(c["note"] == "ambiguous" or c["currency"] is None for c in usable):
        return True
    if len({c["currency"] for c in usable}) > 1:
        return True
    annuals = {money.equivalents(c["amount_cents"], c["period"])["annual_cents"] for c in recurring}
    if len(annuals) > 1 or len({c["amount_cents"] for c in one_time}) > 1:
        return True
    fixed = {c["amount_cents"] for c in recurring + one_time}
    loose_amounts = {c["amount_cents"] for c in loose}
    return bool(loose_amounts - fixed) if fixed else len(loose_amounts) > 1


def _priced(view, primary, period):
    currency, cents = primary["currency"], primary["amount_cents"]
    view.update(currency=currency, amount_cents=cents, period=period,
                stated_text=f"{money.fmt(cents, currency)} {money.STATED_WORDS.get(period, '')}".strip())
    return view


def _recurring(view, primary, one_time):
    _priced(view, primary, primary["period"])
    view.update(money.equivalents(primary["amount_cents"], primary["period"]))
    currency = primary["currency"]
    view.update(monthly_text=money.fmt_period(view["monthly_cents"], currency, "monthly"),
                annual_text=money.fmt_period(view["annual_cents"], currency, "annual"),
                sort_rank=0 if currency == "USD" else 1, sort_cents=view["annual_cents"], note="")
    view["headline"] = view["annual_text"]
    if one_time:
        view["one_time_cents"] = one_time[0]["amount_cents"]
        view["one_time_text"] = money.fmt(view["one_time_cents"], currency) + " one-time"
        view["note"] = "Plus " + view["one_time_text"] + " (not in recurring totals)"
    return view


def _usable(candidates, gated):
    return [c for c in candidates if not (gated and c["source_kind"] == "document")]


def _partition(usable):
    """Split usable candidates into recurring, one-time and loose (no clear period or per-unit) prices."""
    recurring = [c for c in usable if c["period"] in money.PER_YEAR and c["note"] != "per_unit"]
    one_time = [c for c in usable if c["period"] == "one_time" and c["note"] != "per_unit"]
    loose = [c for c in usable if c not in recurring and c not in one_time]
    return recurring, one_time, loose


def _conflicting(usable):
    view = _base("conflicting", usable)
    view["headline"] = "Conflicting prices"
    return view


def _status(recurring, one_time):
    return "recurring" if recurring else "one_time" if one_time else "period_not_stated"


def _stated(view, primary, one_time):
    _priced(view, primary, "one_time" if one_time else None)
    if one_time:
        view.update(one_time_cents=primary["amount_cents"], one_time_text=view["stated_text"], sort_rank=2,
                    sort_cents=primary["amount_cents"])
    elif primary["note"] in ("period_unclear", "per_unit"):
        view["note"] = NOTES[primary["note"]]
    view["headline"] = view["stated_text"]
    return view


def summarize(candidates, gated=False):
    """Cost view for one contract. gated=True withholds prices read from unconfirmed OCR document text."""
    usable = _usable(candidates, gated)
    if not usable:
        return _base("needs_confirmation" if candidates else "not_stated")
    recurring, one_time, loose = _partition(usable)
    if _is_conflict(usable, recurring, one_time, loose):
        return _conflicting(usable)
    primary = (recurring or one_time or loose)[0]
    view = _base(_status(recurring, one_time), [primary] + [c for c in usable if c is not primary])
    if recurring:
        return _recurring(view, primary, one_time)
    return _stated(view, primary, one_time)
