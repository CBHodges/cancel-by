"""Public demo search over synthetic contracts in an isolated Pinecone namespace."""

import hashlib
import logging
import threading
import time
from collections import deque

from ..connectors import pinecone_answers, pinecone_fallback
from ..connectors.pinecone_connector import LIVE, LOCAL, ndjson


LOG = logging.getLogger(__name__)


class DemoSearch:
    """Index only demo records and limit public use of the live Pinecone connector."""

    def __init__(self):
        self.lock = threading.RLock()
        self.calls: deque = deque()
        self.cache: dict = {}

    def _allowed(self):
        now = time.monotonic()
        while self.calls and now - self.calls[0] >= 60:
            self.calls.popleft()
        if len(self.calls) >= 60:
            return False
        self.calls.append(now)
        return True

    def _live(self, pinecone, question, records, top_k):
        current = {str(r["item_id"]): r for r in records if r.get("item_id")}
        digest = hashlib.sha256(ndjson(list(current.values())).encode("utf-8")).hexdigest()
        namespace = "cancelby-demo-" + digest[:16]
        if namespace == pinecone.namespace:
            raise ValueError("demo namespace must differ from the owner namespace")
        key = (id(pinecone), namespace, question, top_k)
        now = time.monotonic()
        cached = self.cache.get(key)
        if cached and now - cached[0] < 60:
            return cached[1]
        if not self._allowed():
            raise RuntimeError("demo search limit reached")
        written = pinecone.ensure_indexed(list(current.values()), namespace)
        matches = self._search(pinecone, question, top_k, namespace, current)
        if written and not matches:
            for _ in range(4):
                time.sleep(1)
                matches = self._search(pinecone, question, top_k, namespace, current)
                if matches:
                    break
        if not matches:
            raise RuntimeError("demo documents are not searchable yet")
        if len(self.cache) >= 128:
            self.cache.pop(next(iter(self.cache)))
        self.cache[key] = (time.monotonic(), matches)
        return matches

    @staticmethod
    def _search(pinecone, question, top_k, namespace, current):
        found = pinecone.search(question, pinecone_answers.search_limit(question, list(current.values()), top_k),
                                namespace=namespace)
        matches = []
        for match in found:
            record = current.get(str(match.get("item_id")))
            if record is not None:
                matches.append(pinecone_fallback.match_view(record, match["score"]))
        return pinecone_answers.refine(question, matches, list(current.values()), top_k)

    def ask(self, pinecone, question, records, top_k=5):
        """Answer from the isolated live demo corpus, or locally when Pinecone is unavailable."""
        if not pinecone.base_url:
            return pinecone.ask(question, records, top_k, local_only=True)
        mode = LOCAL
        matches = None
        try:
            with self.lock:
                if pinecone.documents_api and records:
                    matches = self._live(pinecone, question, records, top_k)
                    mode = LIVE
        except Exception as exc:  # noqa: BLE001 - public demo remains available during connector failures
            LOG.warning("Pinecone demo search failed: %s", type(exc).__name__)
            matches = None
        if matches is None:
            matches = pinecone_fallback.search(question, records, top_k)
        return {"question": question, "answer": pinecone_fallback.answer_for(matches), "mode": mode,
                "provider": "pinecone", "index": pinecone.index, "matches": matches}
