"""Deepgram voice: Nova-3 speech-to-text for voice notes and Aura-2 text-to-speech for the daily briefing.

The Sprites gateway injects the Deepgram API key, so no credential lives in this process. Without a
gateway URL both directions use deterministic local fallbacks (sample transcript, silent WAV clip).
"""

import json
from pathlib import PurePath

import httpx

from ..settings import MAX_DOCUMENT_BYTES
from . import gateway
from .deepgram_briefing import build_briefing_text, silent_wav

__all__ = ["DeepgramConnector", "build_briefing_text", "validate_audio", "AUDIO_EXTENSIONS"]

AUDIO_EXTENSIONS = (".mp3", ".wav", ".m4a", ".webm", ".ogg")
CONTENT_TYPES = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4", ".webm": "audio/webm",
                 ".ogg": "audio/ogg"}
STT_MODEL = "nova-3"
LISTEN_PARAMS = {"model": STT_MODEL, "smart_format": "true", "punctuate": "true", "mip_opt_out": "true"}
SAMPLE_TRANSCRIPT = ("Company: Acme Cloud. Monthly subscription renews on 2027-03-15. "
                     "Notice: 30 calendar days prior to renewal.")
LIVE, LOCAL = "live_deepgram", "local_fallback"


def validate_audio(audio_bytes, filename):
    """Extension, emptiness and 10 MiB checks; returns the lower-case extension or raises ValueError."""
    suffix = PurePath(str(filename or "")).suffix.lower()
    if suffix not in AUDIO_EXTENSIONS:
        raise ValueError(f"unsupported audio type; allowed: {', '.join(AUDIO_EXTENSIONS)}")
    if not audio_bytes:
        raise ValueError("audio file is empty")
    if len(audio_bytes) > MAX_DOCUMENT_BYTES:
        raise ValueError("audio file exceeds 10 MiB")
    return suffix


def transcript_from(payload):
    """results.channels[0].alternatives[0].transcript from a Deepgram listen reply."""
    try:
        return str(payload["results"]["channels"][0]["alternatives"][0]["transcript"]).strip()
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError("Deepgram reply had no transcript") from exc


class DeepgramConnector:
    """Listen/speak client bound to one gateway base URL; '' selects the local fallbacks."""

    def __init__(self, base_url=None, tts_model="aura-2-thalia-en", client=None, timeout=60.0):
        self.explicit, self.tts_model = base_url, tts_model
        self._client, self.timeout, self._base = client, timeout, None

    @property
    def base_url(self):
        """Resolved gateway base URL ('' when Deepgram is not attached)."""
        if self._base is None:
            self._base = gateway.resolve(self.explicit, "deepgram")
        return self._base

    @property
    def mode(self):
        """live_deepgram when a gateway is attached, else local_fallback."""
        return LIVE if self.base_url else LOCAL

    def _post(self, path, **kwargs):
        client = self._client or httpx.Client(timeout=self.timeout)
        try:
            response = client.post(f"{self.base_url}{path}", **kwargs)
            response.raise_for_status()
            return response
        finally:
            if client is not self._client:
                client.close()

    def transcribe_audio(self, audio_bytes, filename, content_type=None, fallback_text=None):
        """Transcript dict for a voice note (live Nova-3, or the deterministic fallback transcript)."""
        suffix = validate_audio(audio_bytes, filename)
        if not self.base_url:
            text = (fallback_text or "").strip() or SAMPLE_TRANSCRIPT
            return {"transcript": text, "mode": LOCAL, "provider": "deepgram", "model": STT_MODEL}
        headers = {"Content-Type": content_type or CONTENT_TYPES[suffix]}
        response = self._post("/v1/listen", params=LISTEN_PARAMS, content=audio_bytes, headers=headers)
        return {"transcript": transcript_from(response.json()), "mode": LIVE, "provider": "deepgram",
                "model": STT_MODEL}

    def synthesize_briefing(self, text, model=None):
        """(audio bytes, media type, mode): Aura-2 MP3 when live, else a short silent WAV clip."""
        if not self.base_url:
            return silent_wav(), "audio/wav", LOCAL
        body = json.dumps({"text": text}).encode("utf-8")
        response = self._post("/v1/speak", params={"model": model or self.tts_model}, content=body,
                              headers={"Content-Type": "application/json"})
        return response.content, "audio/mpeg", LIVE
