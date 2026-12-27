"""Synthetic Smart Agent showcase payload for /demo (zero real data, zero external calls)."""

import copy

from ..analysis.doc_guard import classify_document

SYNTHETIC_RECEIPT = (
    "Receipt #sample-receipt\n"
    "Sample Office Supplies — One-time purchase\n"
    "Subtotal: $1,150.00 | Tax Total: $100.00 | Amount Paid: $1,250.00\n"
    "Paid in full. Thank you for your payment."
)

DEADLINES = [
    {
        "id": "pilot_opt_out",
        "label": "Pilot opt-out deadline",
        "cancel_by": "2027-02-10",
        "notice": "15 days before pilot ends",
        "quote": "Customer may opt out of the initial 60-day pilot with 15 days written notice before February 25, 2027.",
    },
    {
        "id": "annual_renewal_notice",
        "label": "Annual auto-renewal notice",
        "cancel_by": "2027-11-15",
        "notice": "45 days before annual renewal",
        "quote": "After the initial term, this subscription renews annually unless canceled at least 45 days prior to December 30, 2027.",
    },
]

CONDITIONAL_QUESTION = {
    "trigger_quote": "If Customer activates the optional Analytics Add-On prior to March 1, 2027, an additional 30-day cancellation window applies.",
    "question": "Did your team activate the optional Analytics Add-On before March 1, 2027?",
    "why": "Instead of guessing, Cancel-By asks one targeted question before adding a conditional deadline.",
}

READER_OCR = {
    "sprite": "cancelby-reader (zero internet, deny-all egress)",
    "capabilities": [
        "Selective page-by-page OCR for mixed typed + scanned PDFs",
        "EXIF + Tesseract OSD auto-rotation for sideways & upside-down scans",
        "Contrast cleanup and HEIC/HEIF phone-photo decoding offline",
    ],
}


def payload():
    """Return synthetic multi-deadline, conditional-question, non-contract guard and OCR highlights."""
    guard = classify_document(SYNTHETIC_RECEIPT)
    return {
        "contract_title": "Sample Cloud Services — Master Subscription Agreement (Synthetic)",
        "deadlines": copy.deepcopy(DEADLINES),
        "conditional_question": copy.deepcopy(CONDITIONAL_QUESTION),
        "non_contract_guard": {
            "sample_name": "Receipt #sample-receipt (Synthetic)",
            "doc_type": guard["doc_type"],
            "is_non_contract": guard["is_non_contract"],
            "signals": guard["signals"],
            "outcome": "Filtered out as non-contract — 0 false renewal deadlines created.",
        },
        "reader_ocr": copy.deepcopy(READER_OCR),
    }
