"""Find stated contract prices in document text: exact sentence quote, currency, cents and billing period.

Deterministic and conservative. An amount counts only when it carries an explicit currency, sits in a
sentence that talks about a price, and the sentence is not about penalties, late fees, credits, caps or
other unrelated money. Hostile (prompt-injection) text is never read for prices. Nothing is guessed:
an amount whose billing period is not stated keeps period None.
"""

import re

from ..evidence.injection import hostile_regions, in_hostile_region
from ..evidence.offsets import span_to_utf16
from . import money

CODES = r"USD|EUR|GBP|CAD|AUD"
SYMBOL_CODES = {"$": "USD", "US$": "USD", "€": "EUR", "£": "GBP", "C$": "CAD", "CA$": "CAD", "A$": "AUD",
                "AU$": "AUD"}
TAIL = r"(?!\d|,\d|\.\d)"
AMOUNT = re.compile(
    r"(?<![A-Za-z0-9$€£])(?:(?P<sym>US\$|CA\$|AU\$|C\$|A\$|\$|€|£)|(?P<pre>" + CODES + r")\s?)\s?"
    r"(?P<whole>\d{1,3}(?:,\d{3})+|\d+)(?:\.(?P<frac>\d{1,2}))?" + TAIL + r"(?:\s?(?P<post>" + CODES + r")\b)?"
    r"|(?<![\w.,$€£])(?P<whole2>\d{1,3}(?:,\d{3})+|\d+)(?:\.(?P<frac2>\d{1,2}))?" + TAIL + r"\s?(?P<post2>"
    + CODES + r")\b")
SENTENCE = re.compile(r"(?:[^.;!?\n]|[.;!?](?=\S))+[.;!?]?")
PRICE_WORDS = re.compile(r"(?i)\b(?:price[sd]?|pricing|fees?|costs?|charges?|charged|rate|billed|subscription|"
                         r"payable|premium|plan)\b")
TAX_PHRASE = re.compile(r"(?i)\b(?:plus|excluding|excl\.?|before|exclusive of|not including)\s+(?:applicable\s+)?"
                        r"(?:sales\s+)?tax(?:es)?\b")
UNRELATED = re.compile(
    r"(?i)\b(?:penalt\w*|late|overdue|past[- ]due|interest|terminat\w*|early|cancell?ation\s+fees?|liabilit\w*|"
    r"caps?|capped|limit\w*|refund\w*|credits?|discount\w*|deposit\w*|tax\w*|surcharge\w*|reactivat\w*|"
    r"reinstat\w*|damages|insurance|coverage|fines?|chargebacks?|collections?|example|hypothetical|savings?|"
    r"budget\w*|balance|minimum|maximum|ignore|instead)\b")
# Words after "per", "each" or "/" that name a billing period or are not a priced unit at all.
NOT_A_UNIT = (r"calendar|months?|mo|years?|yrs?|annum|quarters?|qtrs?|weeks?|wk|days?|billing|terms?|cycles?|"
              r"periods?|renewal|cent|the|this|that|these|those|our|your|its|their|such|any|of|or|and|applicable|"
              r"agreement|contract|order")
# Quantity-dependent qualifier ("per account", "each workspace", "/endpoint", "per API call", "per-seat").
PER_UNIT = re.compile(r"(?i)(?:\b(?:per|each)[-\s]+|/\s?)(?!(?:" + NOT_A_UNIT + r")\b)[a-z]")
ATTACHED = re.compile(r"(?i)^\s*(?:(?:per|a|an|each|every|/)\s*(?:calendar\s+)?(?P<u>month|mo|year|yr|annum|"
                      r"quarter|qtr)\b|(?P<a>monthly|annually|yearly|quarterly|one[- ]time)\b)")
UNIT_PERIOD = {"month": "monthly", "mo": "monthly", "year": "annual", "yr": "annual", "annum": "annual",
               "quarter": "quarterly", "qtr": "quarterly", "monthly": "monthly", "annually": "annual",
               "yearly": "annual", "quarterly": "quarterly", "one-time": "one_time", "one time": "one_time"}
FAMILIES = {
    "monthly": re.compile(r"(?i)\bmonthly\b|\bper\s+(?:calendar\s+)?month\b|\b(?:each|every|a)\s+month\b|"
                          r"/\s?mo(?:nth)?\b"),
    "annual": re.compile(r"(?i)\bannual(?:ly)?\b|\byearly\b|\bper\s+(?:year|annum)\b|\b(?:each|every|a)\s+year\b|"
                         r"/\s?(?:yr|year)\b"),
    "quarterly": re.compile(r"(?i)\bquarterly\b|\bper\s+quarter\b|\b(?:each|every|a)\s+quarter\b|"
                            r"\bevery\s+(?:three|3)\s+months\b"),
    "one_time": re.compile(r"(?i)\bone[- ]time\b|\bnon-?recurring\b|\bsingle\s+payment\b|\bpaid\s+once\b"),
}


def _sentences(text):
    """(start, end) code-point spans of trimmed sentences; text[start:end] is the exact quote."""
    for match in SENTENCE.finditer(text):
        raw = match.group(0)
        body = raw.strip()
        if body:
            start = match.start() + len(raw) - len(raw.lstrip())
            yield start, start + len(body)


def _currency(m):
    codes = {SYMBOL_CODES[m["sym"]] if m["sym"] else None, m["pre"], m["post"], m["post2"]} - {None}
    return codes.pop() if len(codes) == 1 else None


def _amount(m):
    """(cents, currency) for one AMOUNT match; currency None when its markers disagree."""
    whole, frac = (m["whole"], m["frac"]) if m["whole"] is not None else (m["whole2"], m["frac2"])
    return money.to_cents(whole, frac or ""), _currency(m)


def _period(sentence, after, allow_family):
    """Billing period attached to the amount, else the one period the sentence states; (period, note)."""
    attached = ATTACHED.match(sentence[after:])
    if attached:
        return UNIT_PERIOD.get((attached["u"] or attached["a"]).lower()), None
    if not allow_family:
        return None, None
    found = [name for name, pattern in FAMILIES.items() if pattern.search(sentence)]
    if len(found) == 1:
        return found[0], None
    return None, ("period_unclear" if found else None)


def _price(sentence):
    """{amount_cents, currency, period, note} for a price sentence, or None when it is not one."""
    if not PRICE_WORDS.search(sentence) or UNRELATED.search(TAX_PHRASE.sub(" ", sentence)):
        return None
    matches = list(AMOUNT.finditer(sentence))
    if not matches:
        return None
    parts = [(*_amount(m), *_period(sentence, m.end(), len(matches) == 1)) for m in matches]
    cents, currency, period, note = parts[0]
    if len(parts) > 1:
        annuals = {(c, money.equivalents(a, p)["annual_cents"]) for a, c, p, _ in parts}
        if any(p not in money.PER_YEAR for _, _, p, _ in parts) or len(annuals) != 1:
            note = "ambiguous"
    if PER_UNIT.search(sentence):
        note = "per_unit"
    return {"amount_cents": cents, "currency": currency, "period": period, "note": note}


def candidates(text, source, source_kind="document"):
    """Every stated price in text, in order, each with its exact quote and code-point/UTF-16 offsets."""
    text = text or ""
    hostile, found = hostile_regions(text), []
    for start, end in _sentences(text):
        if in_hostile_region(hostile, start, end):
            continue
        price = _price(text[start:end])
        if price is None:
            continue
        u_start, u_end = span_to_utf16(text, start, end)
        found.append({**price, "quote": text[start:end], "start": start, "end": end, "utf16_start": u_start,
                      "utf16_end": u_end, "source": source, "source_kind": source_kind})
    return found
