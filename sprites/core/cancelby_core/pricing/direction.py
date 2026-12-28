"""Money direction auto-detection: is a contract Money Out (paying), Money In (earning) or No Cost / Neutral?

Deterministic and offline. Role cues only count when the owner's configured name (or an alias) is the party
named in that role, e.g. `Acme LLC ("Consultant")`, `Customer: Acme LLC`, `payable to Acme LLC`. Without an owner
name, or without a clear cue, priced contracts default to Money Out and contracts without money (NDAs,
confidentiality agreements, no stated price) to No Cost / Neutral. Direction is display-only: it never changes a
deadline, a reminder or a record hash, and document text can only ever select one of the three values.
"""

import re

PAYING, EARNING, NEUTRAL = "paying", "earning", "neutral"
VALUES = (PAYING, EARNING, NEUTRAL)
LABELS = {PAYING: "Money Out", EARNING: "Money In", NEUTRAL: "No Cost / Neutral"}
SHORT = {PAYING: "Money Out", EARNING: "Money In", NEUTRAL: "No Cost"}
PRICED = ("recurring", "one_time", "period_not_stated", "conflicting", "needs_confirmation")
MAX_SCAN = 200_000
MAX_ALIASES = 8

BUYER_ROLES = ("buyer", "customer", "subscriber", "client", "tenant", "lessee", "licensee", "purchaser")
SELLER_ROLES = ("seller", "consultant", "provider", "service provider", "contractor", "vendor", "supplier",
                "lessor", "landlord", "licensor")
_ROLE = "|".join(sorted((re.escape(r) for r in BUYER_ROLES + SELLER_ROLES), key=len, reverse=True))
_NO_MONEY = re.compile(r"\b(?:non-?disclosure|confidentiality|mutual nda|nda)\b(?: agreement)?")
_QUOTES = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'", " ": " "})


def aliases(raw):
    """Owner name aliases from a comma-separated setting (blank entries dropped, at most MAX_ALIASES)."""
    if not raw:
        return ()
    items = raw.split(",") if isinstance(raw, str) else list(raw)
    out = []
    for item in items:
        name = " ".join(str(item).split()).casefold()
        if len(name) >= 2 and name not in out:
            out.append(name)
    return tuple(out[:MAX_ALIASES])


def normalize(text):
    """Casefolded, quote-normalised, single-spaced text (bounded so hostile documents stay cheap to scan)."""
    return " ".join((text or "")[:MAX_SCAN].translate(_QUOTES).casefold().split())


def _side(role):
    return PAYING if role in BUYER_ROLES else EARNING


def _patterns(alias):
    """(compiled regex, fixed side or None) cues for one owner alias; None means 'use the matched role word'."""
    name = re.escape(alias)
    return (
        (re.compile(name + r"(?:(?! and | or )[^()\"]){0,60}\( ?"
                    r"(?:the |hereinafter |referred to as |each a )*\"?(" + _ROLE + r")\b"), None),
        (re.compile(name + r",? (?:as|acting as|in its capacity as) (?:the |a |an )?(" + _ROLE + r")\b"), None),
        (re.compile(r"\b(" + _ROLE + r")(?: name| legal name)? ?[:\-] ?" + name), None),
        (re.compile(r"\b(?:bill to|billed to|sold to|invoice to) ?:? ?" + name), PAYING),
        (re.compile(name + r" (?:shall|will|must|agrees to) pay\b"), PAYING),
        (re.compile(r"\b(?:payable to|remit (?:payment )?to|pay to|shall pay|will pay|agrees to pay) ?:? ?"
                    + name), EARNING),
    )


def _votes(text, names):
    votes: dict[str, list[str]] = {PAYING: [], EARNING: []}
    for alias in names:
        for pattern, fixed in _patterns(alias):
            for match in pattern.finditer(text):
                votes[fixed or _side(match.group(1))].append("" if fixed else match.group(1))
    return votes


def _reason(side, cues):
    roles = sorted({c for c in cues if c})
    if roles:
        return f'You are named as "{roles[0]}" in the document'
    return "Payment wording names you as the " + ("payee" if side == EARNING else "payer")


def detect(text, cost_status, owner_aliases=()):
    """{"direction", "reason"} for one contract from its text, its cost status and the owner's name aliases."""
    priced = cost_status in PRICED
    clean = normalize(text)
    if not priced and _NO_MONEY.search(clean[:4000]):
        return {"direction": NEUTRAL, "reason": "Confidentiality agreement with no stated price"}
    votes = _votes(clean, aliases(owner_aliases))
    if len(votes[PAYING]) != len(votes[EARNING]):
        side = PAYING if len(votes[PAYING]) > len(votes[EARNING]) else EARNING
        return {"direction": side, "reason": _reason(side, votes[side])}
    if priced:
        return {"direction": PAYING, "reason": "Priced contract (default: you pay)"}
    return {"direction": NEUTRAL, "reason": "No price stated in the document"}


def view(direction, source, reason=""):
    """Template/JSON fields for an effective direction; source is 'auto' or 'override'."""
    return {"direction": direction, "direction_label": LABELS[direction], "direction_short": SHORT[direction],
            "direction_source": source, "direction_reason": reason if source == "auto" else "Set by you"}
