"""Owner-locked Gmail adapters: a simulated local outbox and the live Sprites Gmail connector."""

import json
import os
from pathlib import Path

from .connector_http import ConnectorTransport
from .errors import RecipientNotAllowedError


def check_recipient(to, owner_address):
    """Allow only the configured owner demo mailbox; no CC, BCC, lists or header tricks."""
    if not owner_address:
        raise RecipientNotAllowedError("no owner demo mailbox is configured")
    if not isinstance(to, str) or to != owner_address or any(c in to for c in ",;\r\n"):
        raise RecipientNotAllowedError("recipient is not the configured owner demo mailbox")
    return to


def compose(item, deadline, days_left, dashboard_url):
    """Subject and body built only from item ID, deadline, days remaining and the dashboard URL."""
    when = f"{days_left} day(s) left" if days_left >= 0 else f"overdue by {-days_left} day(s)"
    subject = f"Cancel-By reminder: {item} cancel by {deadline}"
    body = (f"Item: {item}\nCancel-by date: {deadline}\nStatus: {when}\n"
            f"Review the evidence and decide: {dashboard_url}\n")
    return subject, body


class LocalSimulatedGmail:
    """Writes messages to a JSON outbox; every message is marked simulated and nothing leaves the host."""

    def __init__(self, outbox_path, owner_address):
        self.outbox_path = Path(outbox_path)
        self.owner_address = owner_address

    def _load(self):
        if not self.outbox_path.is_file():
            return []
        return json.loads(self.outbox_path.read_text(encoding="utf-8"))

    def send(self, *, to, subject, body, delivery_key):
        """Record one simulated message and return its message ID."""
        check_recipient(to, self.owner_address)
        messages = self._load()
        message_id = f"sim-{len(messages) + 1:06d}"
        messages.append({"id": message_id, "to": to, "subject": subject, "body": body,
                         "delivery_key": delivery_key, "simulated": True})
        self.outbox_path.parent.mkdir(parents=True, exist_ok=True)
        self.outbox_path.write_text(json.dumps(messages, indent=2), encoding="utf-8")
        return message_id

    def find_sent(self, delivery_key):
        """Message ID previously sent with this delivery key, or None."""
        for message in self._load():
            if message["delivery_key"] == delivery_key:
                return message["id"]
        return None

    def messages(self):
        """All simulated messages (for the dashboard and tests)."""
        return self._load()


class SpritesGmailConnector:
    """Live Gmail through the Sprite's Google Workspace connector (unverified until connected)."""

    simulated = False

    def __init__(self, owner_address, base_url=None, client=None):
        self.owner_address = owner_address
        url = base_url if base_url is not None else os.environ.get("CANCELBY_GMAIL_CONNECTOR_URL")
        self.transport = ConnectorTransport(url, "gmail", client)

    def send(self, *, to, subject, body, delivery_key):
        """Send one owner-only message; the delivery key travels as an idempotency header."""
        check_recipient(to, self.owner_address)
        payload = {"to": [to], "subject": subject, "text": body,
                   "headers": {"X-CancelBy-Delivery-Key": delivery_key}}
        result = self.transport.request("POST", "/messages", json_body=payload)
        return str((result or {}).get("id", ""))

    def find_sent(self, delivery_key):
        """Reconcile an ambiguous send by searching for the delivery key."""
        result = self.transport.request("GET", "/messages", params={"delivery_key": delivery_key})
        matches = (result or {}).get("messages", [])
        return str(matches[0]["id"]) if matches else None
