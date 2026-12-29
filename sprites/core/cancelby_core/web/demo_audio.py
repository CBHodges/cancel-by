"""Public demo briefing audio guard: per-IP request limits, a strict uncached-TTS limit, and cached MP3 reuse."""

import threading
from pathlib import Path

from ..connectors.briefing_audio_cache import BriefingAudioCache, cache_key
from .rate_limit import RateLimiter

LIVE = "live_deepgram"
REQUESTS_PER_MINUTE = 20
SYNTH_PER_IP_PER_HOUR = 3
SYNTH_GLOBAL_PER_HOUR = 30
LIVE_CACHE_CONTROL = "public, max-age=3600"


class RateLimited(Exception):
    """The caller exceeded a demo audio rate limit (reported as HTTP 429)."""


class DemoBriefingAudio:
    """Serves demo briefing audio, calling Deepgram at most once per distinct briefing text and model."""

    def __init__(self, cache_dir, clock=None):
        extra = {"clock": clock} if clock else {}
        self.cache = BriefingAudioCache(Path(cache_dir))
        self.requests = RateLimiter(REQUESTS_PER_MINUTE, 60, **extra)
        self.synth_per_ip = RateLimiter(SYNTH_PER_IP_PER_HOUR, 3600, **extra)
        self.synth_global = RateLimiter(SYNTH_GLOBAL_PER_HOUR, 3600, **extra)
        self._miss_lock = threading.Lock()

    def check_request(self, ip):
        """Count one endpoint request for this client IP; raises RateLimited when over the per-IP limit."""
        if not self.requests.allow(ip):
            raise RateLimited("too many demo audio requests")

    def audio(self, deepgram, text, ip):
        """(audio bytes, media type, mode) for the briefing text; only live misses reach Deepgram."""
        if getattr(deepgram, "mode", LIVE) != LIVE:
            return deepgram.synthesize_briefing(text)
        key = cache_key(text, getattr(deepgram, "tts_model", ""))
        cached = self.cache.get(key)
        if cached is not None:
            return cached, "audio/mpeg", LIVE
        with self._miss_lock:  # single flight: concurrent misses for one text bill Deepgram once
            cached = self.cache.get(key)
            if cached is not None:
                return cached, "audio/mpeg", LIVE
            if not self.synth_per_ip.allow(ip) or not self.synth_global.allow("global"):
                raise RateLimited("demo audio synthesis limit reached")
            audio, media_type, mode = deepgram.synthesize_briefing(text)
            if mode == LIVE:
                self.cache.put(key, audio)
            return audio, media_type, mode
