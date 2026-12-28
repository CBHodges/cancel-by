"""Agent ingestion path: intake checks -> quarantine read -> checkpoint wipe -> extraction -> quote proof."""

import subprocess

import httpx

from ..connectors.reader_client import NotConnectedError as ReaderNotConnected
from ..connectors.reader_client import ReaderBoundaryError
from ..evidence.verify import verify_all
from ..extraction.candidates import CandidateError
from ..extraction.gemini import GeminiResponseError
from ..extraction.gemini import NotConnectedError as GeminiNotConnected
from ..storage.cost_store import CostStore
from ..storage.delete_store import DeleteStore
from ..storage.direction_store import DirectionStore
from ..storage.evidence_store import EvidenceStore
from ..storage.item_store import ItemStore
from ..storage.ops_store import OpsStore
from . import deletion, intake
from .timeline import Timeline


def _failure(request, reason):
    return {"result": {"version": "1.0", "job": request["job"], "original_sha256": request["original_sha256"],
                       "reason": reason}, "diagnostics": {"ocr_invocations": 0}}


class Agent:
    """The autonomous personal agent inside cancelby-core (never opens raw files itself)."""

    def __init__(self, db, clock, settings, reader, extractor, box):
        self.db, self.clock, self.settings = db, clock, settings
        self.reader, self.extractor, self.box = reader, extractor, box
        self.evidence = EvidenceStore(db, clock)
        self.items = ItemStore(db, clock)
        self.ops = OpsStore(db, clock)
        self.costs = CostStore(db, clock)
        self.deletions = DeleteStore(db, clock)
        self.directions = DirectionStore(db, clock)

    def timeline(self, run_id=None):
        """New (or resumed) timeline for a run."""
        return Timeline(self.ops, run_id)

    def ingest(self, data, filename, source, source_ref, tl):
        """Intake one document; duplicates keep a new occurrence but are not re-read."""
        try:
            intake.check_size(data)
            media = intake.media_for(filename, data)
        except intake.IntakeError as exc:
            tl.step("quarantine_read", "rejected", "deterministic", file=filename, reason=exc.code)
            return {"status": "rejected", "reason": exc.code}
        sha = intake.sha256(data)
        if deletion.blocked(self, sha, source):
            tl.step("quarantine_read", "skipped", "deterministic", file=filename, reason="deleted_by_owner")
            return {"status": "deleted"}
        doc_id, created = self.evidence.add_document(sha, media, len(data))
        self.evidence.add_occurrence(doc_id, source, source_ref, filename)
        if not created and self.evidence.latest_artifact(doc_id):
            tl.step("quarantine_read", "duplicate", "deterministic", file=filename, original_sha256=sha)
            return {"status": "duplicate", "doc_id": doc_id}
        self.read(doc_id, sha, media, data, filename, tl)
        return {"status": "ingested", "doc_id": doc_id}

    def read(self, doc_id, sha, media, data, filename, tl):
        """Send bytes to the Reader, store its artifact, record the checkpoint restore."""
        attempt = len(self.db.query("SELECT id FROM artifacts WHERE document_id=?", (doc_id,))) + 1
        request = intake.input_message(intake.job_id(sha, attempt), sha, media, data)
        mode = "live" if self.reader.mode == "live" else "local"
        try:
            envelope, reset_ok = self.reader.read(request, data, self.settings.feature_ocr)
        except (ReaderBoundaryError, ReaderNotConnected, ValueError, OSError, KeyError,
                subprocess.SubprocessError) as exc:
            envelope, reset_ok = _failure(request, "corrupt"), False
            tl.step("quarantine_read", "failed", mode, file=filename, error=type(exc).__name__)
        if not reset_ok:
            envelope = _failure(request, "reset_failed")
        result, diag = envelope["result"], envelope.get("diagnostics", {})
        artifact_id = self.evidence.add_artifact(doc_id, request["job"], envelope, reset_ok)
        tl.step("quarantine_read", "ok" if "text" in result else "failed", mode, file=filename,
                method=result.get("method"), engine=result.get("engine"), reason=result.get("reason"),
                ocr_invocations=diag.get("ocr_invocations", 0), original_sha256=sha)
        tl.step("checkpoint_wipe", "ok" if reset_ok else "failed", mode, file=filename, restored=bool(reset_ok))
        if "text" in result:
            self.extract(doc_id, artifact_id, filename, tl)
        return artifact_id

    def _candidates(self, text, filename, tl):
        mode = "live" if self.extractor.mode == "live" else "simulated"
        try:
            found = self.extractor.extract(text)
        except GeminiNotConnected:
            tl.step("gemini_extraction", "not_connected", "live", file=filename)
            return []
        except CandidateError as exc:
            tl.step("gemini_extraction", "rejected", mode, file=filename, reason=str(exc))
            return []
        except (httpx.HTTPError, GeminiResponseError, ValueError, KeyError, TypeError) as exc:
            tl.step("gemini_extraction", "failed", mode, file=filename, error=type(exc).__name__)
            return []
        tl.step("gemini_extraction", "ok", mode, file=filename, extractor=self.extractor.name,
                candidates=len(found))
        return found

    def extract(self, doc_id, artifact_id, filename, tl):
        """Propose candidates, then prove every quote and meaning against the immutable artifact text."""
        art = self.evidence.latest_artifact(doc_id)
        candidates = self._candidates(art["text"], filename, tl)
        claims = verify_all(art["text"], art["spans"], art["artifact_sha256"], candidates)
        self.evidence.replace_claims(artifact_id, claims, self.extractor.name)
        rejected = sorted({c["error"] for c in claims if c["status"] == "rejected"})
        tl.step("quote_proof", "ok", "deterministic", file=filename,
                verified=sum(1 for c in claims if c["status"] == "verified"),
                rejected=sum(1 for c in claims if c["status"] == "rejected"), rejected_codes=rejected)
        return claims
