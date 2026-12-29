"""Pinecone "Ask Your Contracts": integrated-embedding documents and legacy records through the Sprites gateway.

The gateway injects the Pinecone API key, so no credential lives in this process. Without a gateway
URL answers come from the deterministic local fallback in pinecone_fallback.
"""

import hashlib
import json
import logging
import threading
from urllib.parse import quote

import httpx

from . import gateway, pinecone_answers, pinecone_fallback

API_VERSION = "2025-01"
DOCUMENTS_VERSION = "2026-10"
DOCUMENT_INDEXES = {"cancelby-clauses"}
BATCH_SIZE = 96
FIELDS = ["text", "item_id", "vendor", "cancel_by", "renewal_date", "quote", "status"]
LIVE, LOCAL = "live_pinecone", "local_fallback"
LOG = logging.getLogger(__name__)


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
    """Match views from a Pinecone documents or legacy records search reply."""
    payload = payload or {}
    if "matches" in payload:
        hits = [{"_id": doc.get("_id"), "_score": doc.get("_score"),
                 "fields": {key: doc[key] for key in FIELDS if key in doc}}
                for doc in payload.get("matches") or []]
    else:
        hits = (payload.get("result") or {}).get("hits") or []
    matches = []
    for hit in hits:
        fields = dict(hit.get("fields") or {})
        fields.setdefault("item_id", hit.get("_id"))
        matches.append(pinecone_fallback.match_view(fields, hit.get("_score") or 0.0))
    return matches


def needs_documents(response):
    """Whether the Sprites gateway or Pinecone rejected the legacy records API."""
    if response.status_code == 403:
        return "endpoint is not supported by the Pinecone connector" in response.text
    return response.status_code == 400 and "documents API" in response.text


class PineconeConnector:
    """Search client bound to one gateway base URL; '' disables live calls (local fallback)."""

    def __init__(self, base_url=None, index="cancelby-contracts", namespace="contracts", client=None, timeout=20.0):
        self.explicit, self.index, self.namespace = base_url, index, namespace
        self._client, self.timeout, self._base = client, timeout, None
        self.documents_api = index in DOCUMENT_INDEXES
        self._indexed: dict = {}
        self._lock = threading.RLock()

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

    def _send(self, url, content, content_type, version):
        headers = {"X-Pinecone-Api-Version": version, "Content-Type": content_type}
        client = self._client or httpx.Client(timeout=self.timeout)
        try:
            return client.post(url, content=content, headers=headers)
        finally:
            if client is not self._client:
                client.close()

    def _documents(self, action, payload, namespace=None):
        ns = self.namespace if namespace is None else namespace
        url = (f"{self.base_url}/indexes/{quote(self.index, safe='')}/namespaces/"
               f"{quote(ns, safe='')}/documents/{action}")
        content = json.dumps(payload).encode("utf-8")
        try:
            response = self._send(url, content, "application/json", DOCUMENTS_VERSION)
        except httpx.TransportError:
            response = self._send(url, content, "application/json", DOCUMENTS_VERSION)
        else:
            if response.status_code == 429 or response.status_code >= 500:
                response = self._send(url, content, "application/json", DOCUMENTS_VERSION)
        response.raise_for_status()
        return response

    def _legacy(self, action, content, content_type):
        url = f"{self.base_url}/records/namespaces/{self.namespace}/{action}"
        response = self._send(url, content, content_type, API_VERSION)
        if needs_documents(response):
            self.documents_api = True
            return None
        response.raise_for_status()
        return response

    def _upsert_documents(self, records, namespace=None):
        unique = {}
        for record in records:
            doc = json.loads(ndjson([record]))
            doc["text"] = doc["text"] or doc["_id"]
            doc["title"] = str(record.get("vendor") or doc["_id"])
            unique[doc["_id"]] = doc
        docs = list(unique.values())
        for start in range(0, len(docs), BATCH_SIZE):
            self._documents("upsert", {"documents": docs[start:start + BATCH_SIZE]}, namespace)

    def upsert(self, records):
        """Upsert records into the namespace; returns how many were sent (0 when not attached)."""
        records = [r for r in records if r.get("item_id")]
        if not self.base_url or not records:
            return 0
        if not self.documents_api:
            response = self._legacy("upsert", ndjson(records).encode("utf-8"), "application/x-ndjson")
            if response is not None:
                return len(records)
        self._upsert_documents(records)
        return len(records)

    def ensure_indexed(self, records, namespace=None):
        """Index a document corpus once per change; return whether a new write occurred."""
        records = [r for r in records if r.get("item_id")]
        ns = self.namespace if namespace is None else namespace
        digest = hashlib.sha256(ndjson(records).encode("utf-8")).hexdigest()
        with self._lock:
            if not records or self._indexed.get(ns) == digest:
                return False
            self._upsert_documents(records, ns)
            if len(self._indexed) >= 32:
                self._indexed.pop(next(iter(self._indexed)))
            self._indexed[ns] = digest
            return True

    def search(self, question, top_k=5, namespace=None):
        """Semantic search through Pinecone hosted embeddings; returns match views."""
        if not self.documents_api:
            body = {"query": {"inputs": {"text": question}, "top_k": top_k}, "fields": FIELDS}
            response = self._legacy("search", json.dumps(body).encode("utf-8"), "application/json")
            if response is not None:
                return hits_to_matches(response.json())
        body = {"top_k": top_k, "score_by": [{"type": "embed", "fields": ["text"], "query": question}],
                "include_fields": FIELDS}
        return hits_to_matches(self._documents("search", body, namespace).json())

    def delete_vectors(self, ids, namespace=None):
        """Delete vector/document ids from the namespace; returns how many were sent (0 when not attached)."""
        ids = sorted({str(i) for i in ids or () if i})
        if not self.base_url or not ids:
            return 0
        ns = self.namespace if namespace is None else namespace
        if self.documents_api:
            self._documents("delete", {"ids": ids}, ns)
        else:
            body = json.dumps({"ids": ids, "namespace": ns}).encode("utf-8")
            self._send(f"{self.base_url}/vectors/delete", body, "application/json", API_VERSION).raise_for_status()
        with self._lock:
            self._indexed.pop(ns, None)  # the next ask re-indexes the surviving corpus
        return len(ids)

    def delete_contract(self, item_id):
        """Remove one deleted owner contract's record (its vector id is the item id)."""
        return self.delete_vectors([item_id])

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
                if self.documents_api:
                    self.ensure_indexed(records)
                    limit = pinecone_answers.search_limit(question, records, top_k)
                    matches = pinecone_answers.refine(question, self.search(question, limit), records, top_k)
                else:
                    matches = self.search(question, top_k)
                mode = LIVE
            except Exception as exc:  # noqa: BLE001 - a gateway failure degrades to the deterministic fallback
                LOG.warning("Pinecone search failed: %s", type(exc).__name__)
                matches = None
        if matches is None:
            matches = pinecone_fallback.search(question, records, top_k)
        return {"question": question, "answer": pinecone_fallback.answer_for(matches), "mode": mode,
                "provider": "pinecone", "index": self.index, "matches": matches}
