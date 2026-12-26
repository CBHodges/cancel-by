"""AgentMail inbox polling: new messages -> email ingestion (quarantine for every part) -> date math.

Read-only: messages are fetched with GET only and never modified. Processed message keys are kept in
SQLite meta so each message is read once; a message whose processing fails is retried on the next sync
(document SHA-256 deduplication keeps retries from creating duplicate items).
"""

from ..connectors.agentmail_client import MAX_BYTES, AgentMailTooLarge
from ..pipeline import state
from .email_ingest import ingest_email
from .email_parse import Attachment, ParsedEmail, safe_filename, skip_reason
from .html_text import html_to_text

SEEN_KEY = "agentmail_seen_messages"
MAX_SEEN = 5000
NOT_CONNECTED = ("AgentMail is not connected. Attach the AgentMail connector to the cancelby-core Sprite "
                 "(Fly.io dashboard: Sprites, Connectors), then sync again.")


def _add_attachment(client, ids, att, parsed):
    ctype = str(att.get("content_type") or "")
    name = str(att.get("filename") or "")
    safe = safe_filename(name, ctype, len(parsed.attachments) + 1)
    reason = skip_reason(safe, ctype, att.get("content_disposition") == "inline", len(parsed.attachments))
    if reason is None and int(att.get("size") or 0) > MAX_BYTES:
        reason = "too_large"
    if reason is None:
        try:
            parsed.attachments.append(Attachment(safe, ctype, client.attachment_bytes(*ids, att["attachment_id"])))
        except AgentMailTooLarge:
            reason = "too_large"
    if reason:
        parsed.skipped.append({"name": name or ctype, "reason": reason})


def parsed_message(client, inbox_id, message):
    """ParsedEmail from an AgentMail message (body text, or HTML stripped to text, plus attachments)."""
    parsed = ParsedEmail(subject=str(message.get("subject") or "")[:300], sender=str(message.get("from") or ""),
                         date=str(message.get("timestamp") or ""),
                         text=str(message.get("text") or message.get("extracted_text") or ""),
                         html_text=html_to_text(message.get("html") or message.get("extracted_html") or ""))
    for att in message.get("attachments") or []:
        if isinstance(att, dict) and att.get("attachment_id"):
            _add_attachment(client, (inbox_id, message["message_id"]), att, parsed)
    return parsed


def pending_messages(agent, client):
    """[(inbox_id, message_id)] not yet processed, oldest first."""
    seen = set(agent.ops.get_json(SEEN_KEY, []))
    pending = []
    for inbox in client.list_inboxes():
        inbox_id = inbox.get("inbox_id")
        for message in client.list_messages(inbox_id) if inbox_id else []:
            key = f"{inbox_id}/{message.get('message_id')}"
            if message.get("message_id") and key not in seen:
                pending.append((inbox_id, message["message_id"]))
    return list(reversed(pending))


def _mark_seen(agent, key):
    seen = [k for k in agent.ops.get_json(SEEN_KEY, []) if k != key] + [key]
    agent.ops.put_json(SEEN_KEY, seen[-MAX_SEEN:])


def process_message(agent, client, inbox_id, message_id, tl):
    """Fetch, split and ingest one message; failures are recorded and leave it unseen for a retry."""
    key = f"{inbox_id}/{message_id}"
    try:
        message = client.get_message(inbox_id, message_id)
        parsed = parsed_message(client, inbox_id, message)
        summary = ingest_email(agent, parsed, "agentmail", key, parsed.subject or "email", tl)
    except Exception as exc:  # noqa: BLE001 - one bad message must not stop the rest of the inbox
        tl.step("email_parse", "failed", "live", file=f"message {message_id}", error=type(exc).__name__)
        return {"status": "failed"}
    _mark_seen(agent, key)
    return summary


def sync_inbox(agent, client, tl):
    """One read-only pass over every AgentMail inbox; returns a summary with the run id."""
    mode = getattr(client, "mode", "live")
    if client is None or not client.connected():
        tl.step("inbox_watch", "not_connected", mode, note="AgentMail connector not attached")
        return {"status": "not_connected", "run_id": tl.run_id, "message": NOT_CONNECTED}
    try:
        pending = pending_messages(agent, client)
    except Exception as exc:  # noqa: BLE001 - gateway/HTTP problems are reported, never hidden
        tl.step("inbox_watch", "failed", mode, error=type(exc).__name__)
        return {"status": "failed", "run_id": tl.run_id, "error": type(exc).__name__}
    tl.step("inbox_watch", "ok", mode, messages=len(pending))
    results = [process_message(agent, client, inbox_id, mid, tl) for inbox_id, mid in pending]
    state.recompute(agent, tl)
    return {"status": "ok", "run_id": tl.run_id, "messages": len(pending),
            "ingested": sum(1 for r in results if r.get("status") == "ingested"),
            "failed": sum(1 for r in results if r.get("status") == "failed")}
