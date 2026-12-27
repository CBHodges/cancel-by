"""Lightweight non-contract guard: filters obvious invoices and receipts from renewal tracking."""

import re

RECEIPT_PATTERNS = (
    ("invoice_number", re.compile(r"\binvoice\s*(?:#|no\.?|number)\s*[:\-]?\s*[a-z0-9\-]{2,}", re.I)),
    ("receipt_number", re.compile(r"\breceipt\s*(?:#|no\.?|number)\s*[:\-]?\s*[a-z0-9\-]{2,}", re.I)),
    ("paid_in_full", re.compile(r"\b(?:paid\s+in\s+full|payment\s+received|amount\s+paid)\b", re.I)),
    ("balance_due", re.compile(r"\b(?:balance\s+due|subtotal|total\s+due|tax\s+total)\b", re.I)),
    ("payment_thanks", re.compile(r"\bthank\s+you\s+for\s+your\s+(?:payment|order)\b", re.I)),
    ("order_confirm", re.compile(r"\bone[\-\s]time\s+(?:purchase|payment|charge)\b", re.I)),
)

CONTRACT_TERMS = re.compile(
    r"\b(?:auto[\-\s]?renew\w*|subscription|cancel\s+by|notice\s+period|free\s+trial|"
    r"renews\s+(?:annually|monthly|automatically)|billing\s+cycle|termination\s+notice)\b",
    re.I,
)


def classify_document(text, verified_claims=(), injection_flags=()):
    """Classify a document as a contract or a non-contract invoice/receipt without guessing."""
    if injection_flags or any(c.get("status") == "verified" for c in verified_claims):
        return {"doc_type": "contract", "is_non_contract": False, "signals": [],
                "reason": "verified subscription terms or security review present"}
    raw = text or ""
    if CONTRACT_TERMS.search(raw):
        return {"doc_type": "contract", "is_non_contract": False, "signals": [],
                "reason": "subscription or renewal wording detected"}
    signals = [name for name, pat in RECEIPT_PATTERNS if pat.search(raw)]
    if len(signals) >= 2:
        return {"doc_type": "invoice_or_receipt", "is_non_contract": True, "signals": signals,
                "reason": "non-contract invoice or payment receipt filtered to prevent false deadlines"}
    return {"doc_type": "contract", "is_non_contract": False, "signals": signals,
            "reason": "default contract classification"}
