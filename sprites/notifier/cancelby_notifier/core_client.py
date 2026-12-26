"""Authenticated client for cancelby-core: fetch the reminder projection and report run outcomes."""

import os

import httpx

from .errors import NotConnectedError

TIMEOUT_SECONDS = 20.0


class CoreProjectionClient:
    """Bearer-authenticated JSON client; the token is never logged or included in repr."""

    def __init__(self, base_url=None, token=None, client=None):
        env = os.environ
        self.base_url = (base_url if base_url is not None else env.get("CANCELBY_CORE_URL", "")).rstrip("/")
        self._token = token if token is not None else env.get("CANCELBY_NOTIFIER_TOKEN", "")
        self._client = client

    def _call(self, method, path, **kwargs):
        if not self.base_url or not self._token:
            raise NotConnectedError("core projection endpoint is not configured")
        client = self._client or httpx.Client(timeout=TIMEOUT_SECONDS)
        try:
            headers = {"Authorization": f"Bearer {self._token}"}
            response = client.request(method, f"{self.base_url}{path}", headers=headers, **kwargs)
            response.raise_for_status()
            return response.json() if response.content else None
        finally:
            if client is not self._client:
                client.close()

    def fetch_projection(self, logical_day):
        """GET the fresh reminder projection for one logical Eastern day."""
        return self._call("GET", "/api/notifier/projection", params={"logical_day": logical_day.isoformat()})

    def report(self, payload):
        """POST the run outcome so the dashboard can show the last successful morning run."""
        return self._call("POST", "/api/notifier/runs", json=payload)

    def __repr__(self):
        return f"CoreProjectionClient(base_url={self.base_url!r}, token_set={bool(self._token)})"
