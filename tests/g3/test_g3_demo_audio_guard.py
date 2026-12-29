"""Gate G3 (CB-07): the public demo briefing audio is cached by text hash, persisted on disk and rate limited."""

import httpx
import pytest

from cancelby_core.connectors.briefing_audio_cache import BriefingAudioCache, cache_key
from cancelby_core.connectors.deepgram_connector import DeepgramConnector
from cancelby_core.web import demo_audio
from cancelby_core.web.demo_audio import DemoBriefingAudio, RateLimited
from cancelby_core.web.rate_limit import RateLimiter
from web_support import build

BASE = "http://gateway.test/v1/gateway/deepgram/example-conn"
PATH = "/api/demo/briefing/audio"


def _live(app):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, content=b"ID3-demo-mp3", headers={"Content-Type": "audio/mpeg"})
    app.state.deepgram = DeepgramConnector(BASE, client=httpx.Client(transport=httpx.MockTransport(handler)))
    return seen


def test_repeat_demo_requests_call_deepgram_once(tmp_path):
    client, app, _ = build(tmp_path)
    seen = _live(app)
    for _ in range(3):
        response = client.get(PATH)
        assert response.status_code == 200 and response.content == b"ID3-demo-mp3"
        assert response.headers["x-cancelby-audio-mode"] == "live_deepgram"
        assert response.headers["cache-control"] == "public, max-age=3600"
    assert len(seen) == 1


def test_disk_cache_survives_a_fresh_app(tmp_path):
    client, app, _ = build(tmp_path)
    first = _live(app)
    assert client.get(PATH).content == b"ID3-demo-mp3" and len(first) == 1
    assert list((tmp_path / "demo" / "briefing_audio").glob("*.mp3"))
    restarted, app2, _ = build(tmp_path)
    second = _live(app2)
    assert restarted.get(PATH).content == b"ID3-demo-mp3" and second == []


def test_cache_tiers_and_key_shape(tmp_path):
    key = cache_key("Good morning.", "aura-2-thalia-en")
    assert len(key) == 64 and key != cache_key("Good morning.", "aura-2-other-en")
    cache = BriefingAudioCache(tmp_path, memory_entries=1)
    assert cache.get(key) is None
    cache.put(key, b"mp3")
    cache.put(cache_key("other"), b"mp3-2")
    assert key not in cache.memory and BriefingAudioCache(tmp_path).get(key) == b"mp3"


def test_exceeding_per_ip_limit_returns_429(tmp_path):
    client, app, _ = build(tmp_path)
    for _ in range(demo_audio.REQUESTS_PER_MINUTE):
        assert client.get(PATH).status_code == 200
    limited = client.get(PATH)
    assert limited.status_code == 429 and limited.headers["retry-after"] == "60"


def test_request_limit_is_per_client_ip(tmp_path):
    guard = DemoBriefingAudio(tmp_path)
    for _ in range(demo_audio.REQUESTS_PER_MINUTE):
        guard.check_request("203.0.113.9")
    with pytest.raises(RateLimited):
        guard.check_request("203.0.113.9")
    guard.check_request("198.51.100.7")


def test_uncached_synthesis_has_a_strict_per_ip_limit(tmp_path):
    guard = DemoBriefingAudio(tmp_path)
    calls = []

    class Fake:
        mode, tts_model = "live_deepgram", "m"

        def synthesize_briefing(self, text):
            calls.append(text)
            return b"mp3-" + text.encode(), "audio/mpeg", "live_deepgram"
    for n in range(demo_audio.SYNTH_PER_IP_PER_HOUR):
        assert guard.audio(Fake(), f"text {n}", "203.0.113.9")[0] == f"mp3-text {n}".encode()
    with pytest.raises(RateLimited):
        guard.audio(Fake(), "one more", "203.0.113.9")
    assert guard.audio(Fake(), "text 0", "203.0.113.9")[0] == b"mp3-text 0"  # cached hits still play
    assert len(calls) == demo_audio.SYNTH_PER_IP_PER_HOUR


def test_rate_limiter_window_and_key_bound():
    now = [0.0]
    limiter = RateLimiter(2, 10, max_keys=3, clock=lambda: now[0])
    assert limiter.allow("a") and limiter.allow("a") and not limiter.allow("a")
    now[0] = 11.0
    assert limiter.allow("a")
    for key in ("b", "c", "d", "e"):
        limiter.allow(key)
    assert len(limiter.events) <= 3
