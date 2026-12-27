"""Deterministic local "Ask Your Contracts" search: token-overlap scoring over stored contract records.

Used when no Pinecone gateway is attached and for the public judge demo, so answers are always cited.
"""

import re

TOKEN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
STOPWORDS = frozenset(
    "a an and are as at be by can could do does for from has have how i in is it its me my of on or "
    "should that the their this to was what when which who will with would you your".split())
SEARCH_KEYS = ("vendor", "document", "quotes", "status", "renewal_date", "cancel_by")


def tokens(text):
    """Lower-case word tokens without stopwords (dates such as 2027-01-16 stay whole and split)."""
    found = set()
    for token in TOKEN.findall(str(text or "").lower()):
        if token not in STOPWORDS:
            found.add(token)
            found.update(part for part in token.split("-") if part and part not in STOPWORDS)
    return found


def record_text(record):
    """Searchable text for one record (also the text Pinecone embeds)."""
    parts = []
    for key in SEARCH_KEYS:
        value = record.get(key)
        parts.append(" ".join(value) if isinstance(value, (list, tuple)) else str(value or ""))
    return " | ".join(part for part in parts if part)


def match_view(record, score):
    """Public match shape returned by both the live and the local search."""
    quotes = record.get("quotes") or []
    quote = record.get("quote") or (quotes[0] if quotes else "")
    return {"item_id": record.get("item_id"), "vendor": record.get("vendor"), "cancel_by": record.get("cancel_by"),
            "renewal_date": record.get("renewal_date"), "status": record.get("status"), "quote": quote,
            "score": round(float(score), 4)}


def _best_quote(record, wanted):
    quotes = record.get("quotes") or []
    if not quotes:
        return record.get("quote") or ""
    return max(quotes, key=lambda q: (len(wanted & tokens(q)), -quotes.index(q)))


def search(question, records, top_k=5):
    """Top-k records by token overlap with the question; ties break on item id for determinism."""
    wanted = tokens(question)
    scored = []
    for record in records:
        have = tokens(record_text(record))
        overlap = len(wanted & have)
        if wanted and overlap:
            best = dict(record, quote=_best_quote(record, wanted))
            scored.append((overlap / len(wanted), str(record.get("item_id") or ""), best))
    scored.sort(key=lambda entry: (-entry[0], entry[1]))
    return [match_view(record, score) for score, _, record in scored[:top_k]]


def answer_for(matches):
    """One plain-language sentence summarizing the best cited match."""
    if not matches:
        return "No stored contract matches that question. Try a vendor name, a date or a word like 'notice'."
    top = matches[0]
    when = f"cancel by {top['cancel_by']}" if top.get("cancel_by") else "no proven cancel-by date yet"
    renew = f", renewal {top['renewal_date']}" if top.get("renewal_date") else ""
    quote = f' Proof: "{top["quote"]}"' if top.get("quote") else ""
    more = f" ({len(matches) - 1} more match(es) below.)" if len(matches) > 1 else ""
    return f"{top.get('vendor') or 'Unknown vendor'}: {when}{renew}.{quote}{more}"
