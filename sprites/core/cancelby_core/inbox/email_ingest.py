"""Email ingestion: every supported attachment and the body go through the same quarantine read pipeline.

The body is read as the original .eml when it has a text/plain part (the reader extracts it), otherwise
as a .txt built from the headers and the HTML-stripped text. To avoid needless duplicate items, a body is
skipped only when an attachment was accepted AND the body has no contract or deadline language (a cover
note such as "see attached"); its subject and sender are still recorded on the timeline.
"""

import re

from ..pipeline import intake
from .email_parse import parse_eml

TERMS = re.compile(r"(?i)\b(?:auto-?renew\w*|renew\w*|cancel\w*|notice|trial|terminat\w*|expir\w*|billing|"
                   r"subscription|contract|deadline)\b")
ACCEPTED = ("ingested", "duplicate", "deleted")  # "deleted": known bytes the owner removed


def body_has_terms(text):
    """True when body text carries contract/deadline language and at least one number."""
    return bool(text and TERMS.search(text) and re.search(r"\d", text))


def _stem(label, subject):
    raw = re.sub(r"\.(eml|txt)$", "", label or "", flags=re.I) or subject or "email"
    return re.sub(r"[^\w\- .,()&]+", "", raw).strip(" .")[:80] or "email"


def body_document(parsed, label):
    """(bytes, filename) for the body read, or None when the email has nothing to read."""
    stem = _stem(label, parsed.subject)
    if parsed.raw is not None and (parsed.text.strip() or not parsed.html_text.strip()):
        name = label if str(label or "").lower().endswith(".eml") else f"{stem}.eml"
        return parsed.raw, name  # the reader extracts text/plain (or honestly reports a blank body)
    text = parsed.text.strip() or parsed.html_text.strip()
    if not text:
        return None
    header = [f"{name}: {value}" for name, value in (("Subject", parsed.subject), ("From", parsed.sender),
                                                     ("Date", parsed.date)) if value]
    return ("\n".join(header + ["", text]) + "\n").encode("utf-8"), f"{stem} (email body).txt"


def _safe_ingest(agent, data, filename, source, ref, tl):
    try:
        return agent.ingest(data, filename, source, ref, tl)
    except Exception as exc:  # noqa: BLE001 - one bad part must not abort the rest of the email
        tl.step("quarantine_read", "failed", "deterministic", file=filename, stage="ingest",
                error=type(exc).__name__)
        return {"status": "failed"}


def _record_parse(parsed, label, tl, body_read):
    tl.step("email_parse", "ok", "deterministic", file=label, subject=parsed.subject or None,
            attachments=len(parsed.attachments), skipped=[s["name"] for s in parsed.skipped] or None,
            body="read" if body_read else "cover note (no contract terms)")


def ingest_email(agent, parsed, source, source_ref, label, tl):
    """Ingest attachments, then the body when needed; returns a summary with per-document outcomes."""
    documents = []
    for index, att in enumerate(parsed.attachments, start=1):
        outcome = _safe_ingest(agent, att.data, att.filename, source, f"{source_ref}#attachment-{index}", tl)
        documents.append({"file": att.filename, **outcome})
    accepted = any(d.get("status") in ACCEPTED for d in documents)
    read_body = not accepted or body_has_terms(parsed.text or parsed.html_text)
    simple = not parsed.attachments and not parsed.skipped and parsed.raw is not None and parsed.text.strip()
    if not simple:
        _record_parse(parsed, label, tl, read_body)
    body = body_document(parsed, label) if read_body else None
    if body is not None:
        outcome = _safe_ingest(agent, body[0], body[1], source, source_ref, tl)
        documents.append({"file": body[1], "body": True, **outcome})
    return summarize(documents)


def summarize(documents):
    """Overall status: ingested if anything new was read, duplicate if all seen before, else rejected."""
    statuses = {d.get("status") for d in documents}
    status = "ingested" if "ingested" in statuses else "duplicate" if "duplicate" in statuses else "rejected"
    return {"status": status, "email": True, "documents": documents}


def ingest_file(agent, data, filename, source, source_ref, tl):
    """Route .eml files through email splitting; every other file goes straight to the agent."""
    if not str(filename or "").lower().endswith(".eml"):
        return agent.ingest(data, filename, source, source_ref, tl)
    try:
        intake.check_size(data)  # 10 MiB / empty limits apply before any parsing
        intake.media_for(filename, data)
        parsed = parse_eml(data)
    except Exception:  # noqa: BLE001 - unparseable mail is handed to the reader as-is (it reports corrupt)
        return agent.ingest(data, filename, source, source_ref, tl)
    return ingest_email(agent, parsed, source, source_ref, filename, tl)
