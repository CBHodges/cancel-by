"""Shared live-connector transport: JSON over HTTP to a Sprites-attached connector endpoint.

The Sprite connector holds the account authorization; this process never stores API keys.
An unset endpoint raises NotConnectedError before any network activity.
"""

import httpx

from .errors import NotConnectedError

TIMEOUT_SECONDS = 20.0


class ConnectorTransport:
    """Minimal JSON client bound to one connector base URL."""

    def __init__(self, base_url, name, client=None):
        self.base_url = (base_url or "").rstrip("/")
        self.name = name
        self._client = client

    def _require(self):
        if not self.base_url:
            raise NotConnectedError(f"{self.name} connector is not connected")

    def _http(self):
        return self._client or httpx.Client(timeout=TIMEOUT_SECONDS)

    def request(self, method, path, *, json_body=None, params=None):
        """Send one request and return the decoded JSON body (None for empty bodies)."""
        self._require()
        client = self._http()
        try:
            response = client.request(method, f"{self.base_url}{path}", json=json_body, params=params)
            response.raise_for_status()
            return response.json() if response.content else None
        finally:
            if client is not self._client:
                client.close()

    def __repr__(self):
        return f"ConnectorTransport(name={self.name!r}, connected={bool(self.base_url)})"
