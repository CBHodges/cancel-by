"""Read-only AgentMail access through the Sprites AgentMail connector gateway (GET requests only).

The gateway injects the AgentMail API key, so no credential lives in this process. Paths follow the
AgentMail v0 API: /v0/inboxes, /v0/inboxes/{inbox}/messages, .../messages/{id} and
.../messages/{id}/attachments/{attachment_id}, which returns JSON metadata with a short-lived signed
`download_url` for the bytes. This client never sends, deletes, labels or otherwise modifies email.
"""

import time
from urllib.parse import quote

import httpx

from . import gateway

MAX_BYTES = 10 * 1024 * 1024
PAGE_LIMIT = 50
MAX_PAGES = 4
REDISCOVER_SECONDS = 60


class AgentMailNotConnected(RuntimeError):
    """The AgentMail connector is not attached to this Sprite."""


class AgentMailTooLarge(ValueError):
    """An attachment exceeds the 10 MiB document limit."""


def _seg(value):
    return quote(str(value), safe="@.-_+")


class AgentMailClient:
    """Thin GET-only client bound to the discovered gateway base URL (rediscovered when missing)."""

    mode = "live"

    def __init__(self, base_url=None, client=None, timeout=30.0, env=None, runner=None):
        self.explicit = base_url
        self._client, self.timeout, self.env, self.runner = client, timeout, env, runner
        self._base, self._checked = None, None

    def base_url(self):
        """Gateway base URL, or '' when the connector is not attached (discovery retried each minute)."""
        if self.explicit is not None:
            return self.explicit.rstrip("/")
        if self._base is None and (self._checked is None or time.monotonic() - self._checked >= REDISCOVER_SECONDS):
            self._checked = time.monotonic()
            self._base = gateway.discover("agentmail", self.env, self.runner)
        return self._base or ""

    def connected(self):
        """True when a gateway URL is available."""
        return bool(self.base_url())

    def _call(self, fn):
        client = self._client or httpx.Client(timeout=self.timeout, follow_redirects=True)
        try:
            return fn(client)
        finally:
            if client is not self._client:
                client.close()

    def get_json(self, path, params=None):
        """GET {gateway}{path} and decode the JSON reply."""
        base = self.base_url()
        if not base:
            raise AgentMailNotConnected("AgentMail connector is not connected")

        def go(client):
            response = client.get(f"{base}{path}", params=params)
            response.raise_for_status()
            return response.json()
        return self._call(go)

    def _paged(self, path, key, limit=PAGE_LIMIT):
        found, token = [], None
        for _ in range(MAX_PAGES):
            params = {"limit": limit, **({"page_token": token} if token else {})}
            page = self.get_json(path, params)
            found += [entry for entry in page.get(key) or [] if isinstance(entry, dict)]
            token = page.get("next_page_token")
            if not token:
                break
        return found

    def list_inboxes(self):
        """Inboxes visible to the connector ([{inbox_id, ...}])."""
        return self._paged("/v0/inboxes", "inboxes")

    def list_messages(self, inbox_id):
        """Most recent messages of one inbox (newest first, bounded pages)."""
        return self._paged(f"/v0/inboxes/{_seg(inbox_id)}/messages", "messages")

    def get_message(self, inbox_id, message_id):
        """Full message: subject, from, text, html, attachments[{attachment_id, filename, size, ...}]."""
        return self.get_json(f"/v0/inboxes/{_seg(inbox_id)}/messages/{_seg(message_id)}")

    def attachment_bytes(self, inbox_id, message_id, attachment_id):
        """Attachment bytes via the metadata's signed download_url, capped at 10 MiB while streaming."""
        meta = self.get_json(f"/v0/inboxes/{_seg(inbox_id)}/messages/{_seg(message_id)}/attachments/"
                             f"{_seg(attachment_id)}")
        if int(meta.get("size") or 0) > MAX_BYTES:
            raise AgentMailTooLarge("attachment exceeds 10 MiB")
        url = str(meta.get("download_url") or "")
        if not url.startswith("https://"):
            raise ValueError("attachment has no https download_url")
        return self._call(lambda client: _capped_download(client, url))


def _capped_download(client, url):
    with client.stream("GET", url, follow_redirects=True) as response:
        response.raise_for_status()
        declared = response.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > MAX_BYTES:
            raise AgentMailTooLarge("attachment exceeds 10 MiB")
        body = bytearray()
        for chunk in response.iter_bytes():
            body += chunk
            if len(body) > MAX_BYTES:
                raise AgentMailTooLarge("attachment exceeds 10 MiB")
        return bytes(body)
