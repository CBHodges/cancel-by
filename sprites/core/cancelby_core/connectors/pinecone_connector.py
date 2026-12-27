"""Pinecone "Ask Your Contracts": integrated-embedding records upsert/search through the Sprites gateway.

The gateway injects the Pinecone API key, so no credential lives in this process. Without a gateway
URL (or for the public demo) answers come from the deterministic local fallback in pinecone_fallback.
"""

import json

import httpx

from . import gateway, pinecone_fallback

API_VERSION = "2025-01"
FIELDS = ["text", "item_id", "vendor", "cancel_by", "renewal_date", "quote", "status"]
LIVE, LOCAL = "live_pinecone", "local_fallback"


def ndjson(records):
    """Newline-delimited upsert body in the Pinecone integrated-records shape."""
    lines = []
    for record in records:
        quotes = record.get("quotes") or []
        lines.append(json.dumps({
            "_id": str(record["item_id"]), "text": pinecone_fallback.record_text(record),
            "item_id": str(record["item_id"]), "vendor": record.get("vendor") or "",
            "cancel_by": record.get("cancel_by") or "", "renewal_date": record.get("renewal_date") or "",
            "quote": record.get("quote") or (quotes[0] if quotes else ""), "status": record.get("status") or ""}))
    return "\n".join(lines) + "\n"


def hits_to_matches(payload):
    """Match views from a Pinecone records search reply."""
    hits = ((payload or {}).get("result") or {}).get("hits") or []
    matches = []
    for hit in hits:
        fields = dict(hit.get("fields") or {})
        fields.setdefault("item_id", hit.get("_id"))
        matches.append(pinecone_fallback.match_view(fields, hit.get("_score") or 0.0))
    return matches


class PineconeConnector:
    """Records API client bound to one gateway base URL; '' disables live calls (local fallback)."""

    def __init__(self, base_url=None, index="cancelby-contracts", namespace="contracts", client=None, timeout=20.0):
        self.explicit, self.index, self.namespace = base_url, index, namespace
        self._client, self.timeout, self._base = client, timeout, None

    @property
    def base_url(self):
        """Resolved gateway base URL ('' when Pinecone is not attached)."""
        if self._base is None:
            self._base = gateway.resolve(self.explicit, "pinecone")
        return self._base

    @property
    def mode(self):
        """live_pinecone when a gateway is attached, else local_fallback."""
        return LIVE if self.base_url else LOCAL

    def _post(self, action, content, content_type):
        url = f"{self.base_url}/records/namespaces/{self.namespace}/{action}"
        headers = {"X-Pinecone-Api-Version": API_VERSION, "Content-Type": content_type}
        client = self._client or httpx.Client(timeout=self.timeout)
        try:
            response = client.post(url, content=content, headers=headers)
            response.raise_for_status()
            return response
        finally:
            if client is not self._client:
                client.close()

    def upsert(self, records):
        """Upsert records into the namespace; returns how many were sent (0 when not attached)."""
        records = [r for r in records if r.get("item_id")]
        if not self.base_url or not records:
            return 0
        self._post("upsert", ndjson(records).encode("utf-8"), "application/x-ndjson")
        return len(records)

    def search(self, question, top_k=5):
        """Semantic search through Pinecone hosted embeddings; returns match views."""
        body = {"query": {"inputs": {"text": question}, "top_k": top_k}, "fields": FIELDS}
        response = self._post("search", json.dumps(body).encode("utf-8"), "application/json")
        return hits_to_matches(response.json())

    def index_records(self, records):
        """Best-effort indexing hook: never raises, so ingestion never fails when Pinecone is offline."""
        try:
            return self.upsert(records)
        except Exception:  # noqa: BLE001 - indexing is optional; the local fallback still answers
            return 0

    def ask(self, question, records, top_k=5, local_only=False):
        """Cited answer: live Pinecone when attached (falls back locally on any error), else local scoring."""
        mode, matches = LOCAL, None
        if self.base_url and not local_only:
            try:
                matches, mode = self.search(question, top_k), LIVE
            except Exception:  # noqa: BLE001 - a gateway failure degrades to the deterministic fallback
                matches = None
        if matches is None:
            matches = pinecone_fallback.search(question, records, top_k)
        return {"question": question, "answer": pinecone_fallback.answer_for(matches), "mode": mode,
                "provider": "pinecone", "index": self.index, "matches": matches}
