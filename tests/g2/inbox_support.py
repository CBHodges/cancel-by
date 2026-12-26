"""Inbox/calendar test helpers: email builders, a media-recording reader and a mocked AgentMail gateway."""

import json
from email.message import EmailMessage

import httpx

from cancelby_core.connectors.agentmail_client import AgentMailClient
from core_support import FIXTURES, InProcessReader

GATEWAY = "http://sprite.internal/v1/gateway/agentmail/TESTCONN"
CDN = "https://cdn.agentmail.test/att"
INBOX = "cancelby@agentmail.to"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64


def fixture_bytes(name):
    """Raw bytes of an original fixture (e.g. 'F02_annual_contract.pdf')."""
    return (FIXTURES / "originals" / name).read_bytes()


def fixture_text(name):
    """Text of an original text fixture."""
    return fixture_bytes(name).decode("utf-8")


def make_email(body=None, html=None, attachments=(), subject="Your subscription", sender="Billing <b@x.test>"):
    """Raw .eml bytes. attachments: [(filename, maintype, subtype, data[, disposition])]."""
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, sender, "owner@x.test"
    if body is not None:
        msg.set_content(body)
    if html is not None:
        if body is None:
            msg.set_content(html, subtype="html")
        else:
            msg.add_alternative(html, subtype="html")
    for name, maintype, subtype, data, *rest in attachments:
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=name,
                           disposition=rest[0] if rest else "attachment")
    return bytes(msg)


class RecordingReader(InProcessReader):
    """In-process reader that records the media type of every quarantine read."""

    def __init__(self, workdir=None):
        super().__init__(workdir)
        self.media = []

    def read(self, request, content, ocr_enabled):
        """Record, then read through the real reader library with contract checks."""
        self.media.append(request["media"])
        return super().read(request, content, ocr_enabled)


class FakeAgentMail:
    """Mocked AgentMail gateway + CDN: messages {id: message JSON}, blobs {attachment_id: bytes}."""

    def __init__(self, messages=None, blobs=None):
        self.messages = dict(messages or {})
        self.blobs = dict(blobs or {})
        self.requests = []

    def _attachment(self, mid, aid):
        att = next(a for a in self.messages[mid].get("attachments", []) if a["attachment_id"] == aid)
        return {**att, "download_url": f"{CDN}/{aid}", "expires_at": "2027-01-01T00:00:00Z"}

    def handle(self, request):
        """Route one request like the gateway would."""
        self.requests.append(request)
        path = request.url.path
        if str(request.url).startswith(CDN):
            return httpx.Response(200, content=self.blobs[path.rsplit("/", 1)[1]])
        parts = path.split("/v0/inboxes")[1].strip("/").split("/")
        if parts == [""]:
            return httpx.Response(200, json={"count": 1, "inboxes": [{"inbox_id": INBOX}]})
        if len(parts) == 2:
            items = [{"message_id": mid, "inbox_id": INBOX} for mid in reversed(list(self.messages))]
            return httpx.Response(200, json={"count": len(items), "messages": items})
        if len(parts) == 3:
            return httpx.Response(200, json=self.messages[parts[2]])
        return httpx.Response(200, json=self._attachment(parts[2], parts[4]))

    def client(self):
        """AgentMailClient bound to this fake through an httpx MockTransport."""
        return AgentMailClient(base_url=GATEWAY, client=httpx.Client(transport=httpx.MockTransport(self.handle)))


def message(mid, text=None, html=None, attachments=(), subject="Renewal notice"):
    """AgentMail message JSON (attachments: [(attachment_id, filename, content_type, size)])."""
    msg = {"message_id": mid, "inbox_id": INBOX, "subject": subject, "from": "Billing <b@x.test>",
           "timestamp": "2027-01-02T10:00:00Z",
           "attachments": [{"attachment_id": a, "filename": f, "content_type": c, "size": s}
                           for a, f, c, s in attachments]}
    if text is not None:
        msg["text"] = text
    if html is not None:
        msg["html"] = html
    return json.loads(json.dumps(msg))
