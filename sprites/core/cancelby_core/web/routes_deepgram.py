"""Deepgram routes: voice-note upload into the proof pipeline and the spoken daily briefing (owner and demo)."""

import re
from pathlib import PurePath

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from ..connectors.deepgram_connector import build_briefing_text
from ..pipeline import runs, state
from ..settings import MAX_DOCUMENT_BYTES
from . import contract_records, multipart_form
from .auth import require_csrf, require_owner
from .client_ip import client_ip
from .demo_audio import LIVE_CACHE_CONTROL, RateLimited

router = APIRouter()
FORM_OVERHEAD = 64 * 1024


def _enabled(request):
    if not request.app.state.settings.feature_deepgram:
        raise HTTPException(status_code=503, detail="Deepgram voice features are turned off")
    return request.app.state.deepgram


async def _read_capped(request):
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_DOCUMENT_BYTES + FORM_OVERHEAD:
        raise HTTPException(status_code=413, detail="audio exceeds 10 MiB")
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_DOCUMENT_BYTES + FORM_OVERHEAD:
            raise HTTPException(status_code=413, detail="audio exceeds 10 MiB")
    return bytes(body)


def _note_name(filename):
    stem = re.sub(r"[^\w\-]+", "_", PurePath(str(filename or "voice")).stem).strip("_")[:60] or "voice"
    return f"{stem}_voice_note.txt"


def note_text(transcript):
    """Voice-note document text: one spoken sentence per line, so each quote is verified on its own."""
    sentences = re.split(r"(?<=[.!?])\s+", transcript.strip())
    return "\n".join(s for s in sentences if s) + "\n"


def _item_for(agent, outcome):
    doc_id = outcome.get("doc_id") if isinstance(outcome, dict) else None
    item = next((i for i in agent.items.items() if i["document_id"] == doc_id), None)
    if item is None:
        return None
    return next((row for row in state.table_of_contents(agent) if row["item"] == item["id"]), None)


def _audio_response(audio, media_type, mode, cache_control="no-store"):
    return Response(content=audio, media_type=media_type, headers={
        "X-CancelBy-Audio-Mode": mode, "X-CancelBy-Provider": "deepgram", "Cache-Control": cache_control})


def _audio(deepgram, text):
    return _audio_response(*deepgram.synthesize_briefing(text))


@router.post("/api/voice/upload")
async def voice_upload(request: Request, session=Depends(require_csrf)):
    """Transcribe a voice note, then prove and compute its deadline through the normal document pipeline."""
    deepgram = _enabled(request)
    try:
        fields = multipart_form.parse(request.headers.get("content-type", ""), await _read_capped(request))
    except multipart_form.FormError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    filename, content_type, audio = fields.get("file") or (None, None, b"")
    if len(audio) > MAX_DOCUMENT_BYTES:
        raise HTTPException(status_code=413, detail="audio exceeds 10 MiB")
    try:
        heard = deepgram.transcribe_audio(audio, filename or "", content_type,
                                          multipart_form.text_field(fields, "fallback_text"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - gateway/HTTP failures are reported, never hidden
        raise HTTPException(status_code=502, detail="Deepgram transcription failed") from exc
    agent = request.app.state.agent
    outcome, run_id = runs.upload(agent, note_text(heard["transcript"]).encode("utf-8"), _note_name(filename))
    contract_records.index_owner_items(request.app.state)
    return {"transcript": heard["transcript"], "mode": heard["mode"], "provider": "deepgram",
            "item": _item_for(agent, outcome), "outcome": outcome, "run_id": run_id}


@router.get("/api/briefing/audio")
def briefing_audio(request: Request, session=Depends(require_owner)):
    """Spoken daily briefing of the owner's upcoming cancel-by deadlines."""
    deepgram = _enabled(request)
    agent = request.app.state.agent
    return _audio(deepgram, build_briefing_text(state.table_of_contents(agent), agent.clock.as_of().isoformat()))


@router.get("/api/demo/briefing/audio")
def demo_briefing_audio(request: Request):
    """Public judge-demo briefing (synthetic data only): per-IP rate limited, live MP3 cached by text hash."""
    deepgram = _enabled(request)
    guard = request.app.state.demo_audio
    ip = client_ip(request, request.app.state.settings.trusted_proxies)
    try:
        guard.check_request(ip)
        _, rows, as_of = contract_records.demo_corpus(request.app.state)
        audio, media_type, mode = guard.audio(deepgram, build_briefing_text(rows, as_of), ip)
    except RateLimited as exc:
        raise HTTPException(status_code=429, detail="too many demo audio requests; try again later",
                            headers={"Retry-After": "60"}) from exc
    return _audio_response(audio, media_type, mode, LIVE_CACHE_CONTROL if mode == "live_deepgram" else "no-store")
