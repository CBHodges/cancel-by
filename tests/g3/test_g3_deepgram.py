"""Gate G3: Deepgram voice notes (Nova-3) and the spoken daily briefing (Aura-2), live shapes and fallbacks."""

import json
import struct

import httpx
import pytest

from cancelby_core import partners
from cancelby_core.connectors.deepgram_connector import (SAMPLE_TRANSCRIPT, DeepgramConnector,
                                                         build_briefing_text, validate_audio)
from cancelby_core.settings import MAX_DOCUMENT_BYTES, from_env
from cancelby_core.web.routes_deepgram import note_text
from web_support import build, login

BASE = "http://gateway.test/v1/gateway/deepgram/example-conn"
SPOKEN = ("Company: Example Voice Ltd. This subscription renews automatically every calendar month on day 15. "
          "The next renewal date is 2027-03-15. "
          "Cancellation notice must be received 30 calendar days before the renewal date. "
          "For this demonstration contract, subtract 30 days from the renewal date; "
          "do not count the renewal date as a notice day.")


def _recorder(reply=None, content=None):
    seen = []

    def handler(request):
        seen.append(request)
        if content is not None:
            return httpx.Response(200, content=content, headers={"Content-Type": "audio/mpeg"})
        return httpx.Response(200, json=reply)
    return httpx.Client(transport=httpx.MockTransport(handler)), seen


def _owner(tmp_path):
    client, app, creds = build(tmp_path)
    return client, app, login(client, creds)


def _upload(client, headers, name="memo.wav", data=b"RIFF-audio-bytes", **form):
    return client.post("/api/voice/upload", files={"file": (name, data, "audio/wav")}, data=form, headers=headers)


def test_settings_defaults_env_and_flags():
    defaults = from_env({})
    assert defaults.feature_deepgram is True and defaults.flags["deepgram"] is True
    assert defaults.deepgram_tts_model == "aura-2-thalia-en"
    custom = from_env({"FEATURE_DEEPGRAM": "off", "CANCELBY_DEEPGRAM_TTS_MODEL": "aura-2-example-en"})
    assert custom.feature_deepgram is False and custom.flags["deepgram"] is False
    assert partners.default_deepgram(custom, env={}).tts_model == "aura-2-example-en"
    assert partners.default_deepgram(custom, env={}).mode == "local_fallback"


@pytest.mark.parametrize("name", ["a.mp3", "b.WAV", "c.m4a", "d.webm", "e.Ogg"])
def test_validate_audio_accepts_allowed_extensions(name):
    assert validate_audio(b"x", name) == name[name.rindex("."):].lower()


@pytest.mark.parametrize("name,data", [("a.txt", b"x"), ("noext", b"x"), ("a.wav", b""),
                                       ("a.wav", b"x" * (MAX_DOCUMENT_BYTES + 1))])
def test_validate_audio_rejects_bad_input(name, data):
    with pytest.raises(ValueError):
        DeepgramConnector("").transcribe_audio(data, name)


def test_local_fallback_transcript_and_wav():
    connector = DeepgramConnector("")
    sample = connector.transcribe_audio(b"x", "a.wav")
    assert sample == {"transcript": SAMPLE_TRANSCRIPT, "mode": "local_fallback", "provider": "deepgram",
                      "model": "nova-3"}
    assert connector.transcribe_audio(b"x", "a.ogg", fallback_text=" typed ")["transcript"] == "typed"
    audio, media_type, mode = connector.synthesize_briefing("hello")
    assert (media_type, mode) == ("audio/wav", "local_fallback")
    assert audio[:4] == b"RIFF" and audio[8:16] == b"WAVEfmt "
    assert struct.unpack("<I", audio[4:8])[0] == len(audio) - 8
    assert audio[36:40] == b"data" and struct.unpack("<I", audio[40:44])[0] == len(audio) - 44 > 0


def test_live_listen_request_shape():
    reply = {"results": {"channels": [{"alternatives": [{"transcript": " Spoken words. "}]}]}}
    http, seen = _recorder(reply)
    heard = DeepgramConnector(BASE, client=http).transcribe_audio(b"abc", "note.m4a")
    request = seen[0]
    assert request.url.path.endswith("/v1/listen") and request.content == b"abc"
    assert dict(request.url.params) == {"model": "nova-3", "smart_format": "true", "punctuate": "true",
                                        "mip_opt_out": "true"}
    assert request.headers["content-type"] == "audio/mp4"
    assert heard == {"transcript": "Spoken words.", "mode": "live_deepgram", "provider": "deepgram", "model": "nova-3"}
    DeepgramConnector(BASE, client=http).transcribe_audio(b"abc", "n.wav", content_type="audio/x-wav")
    assert seen[1].headers["content-type"] == "audio/x-wav"
    bad, _ = _recorder({"results": {}})
    with pytest.raises(ValueError):
        DeepgramConnector(BASE, client=bad).transcribe_audio(b"abc", "n.wav")


def test_live_speak_request_shape():
    http, seen = _recorder(content=b"ID3-mp3")
    audio, media_type, mode = DeepgramConnector(BASE, client=http).synthesize_briefing("Hi there")
    assert (audio, media_type, mode) == (b"ID3-mp3", "audio/mpeg", "live_deepgram")
    assert seen[0].url.path.endswith("/v1/speak") and seen[0].url.params["model"] == "aura-2-thalia-en"
    assert json.loads(seen[0].content) == {"text": "Hi there"}
    DeepgramConnector(BASE, client=http).synthesize_briefing("x", model="aura-2-other-en")
    assert seen[1].url.params["model"] == "aura-2-other-en"


def test_briefing_text_orders_skips_keep_and_caps():
    rows = [{"company": "Later Co", "date": "2027-01-20", "days_remaining": 10, "decision": "not_decided"},
            {"company": "Soon Co", "date": "2027-01-11", "days_remaining": 1, "decision": "not_decided"},
            {"company": "Kept Co", "date": "2027-01-12", "days_remaining": 2, "decision": "keep"},
            {"company": "Past Co", "date": "2026-12-01", "days_remaining": -5, "decision": "not_decided"},
            {"company": "Unknown", "date": None, "days_remaining": None, "decision": "not_decided"}]
    text = build_briefing_text(rows, as_of="2027-01-10")
    assert text.startswith("Good morning.") and "January 10, 2027" in text and "2 upcoming" in text
    assert text.index("Soon Co") < text.index("Later Co") and "tomorrow" in text and "in 10 days" in text
    assert "Kept Co" not in text and "Past Co" not in text
    assert "No upcoming" in build_briefing_text([], None)
    many = [dict(rows[0], company=f"Co {n}") for n in range(7)]
    assert "2 more are listed" in build_briefing_text(many)


def test_note_text_puts_each_sentence_on_its_own_line():
    assert note_text(SAMPLE_TRANSCRIPT).splitlines() == [
        "Company: Acme Cloud.", "Monthly subscription renews on 2027-03-15.",
        "Notice: 30 calendar days prior to renewal."]


def test_voice_upload_proves_spoken_deadline(tmp_path):
    client, app, csrf = _owner(tmp_path)
    response = _upload(client, csrf, name="Renewal Memo.webm", fallback_text=SPOKEN)
    data = response.json()
    assert response.status_code == 200 and data["mode"] == "local_fallback" and data["provider"] == "deepgram"
    assert data["transcript"] == SPOKEN
    item = data["item"]
    assert item["company"] == "Example Voice Ltd." and item["date"] == "2027-02-13"
    assert item["source_fixture"] == "Renewal_Memo_voice_note.txt"
    assert any("30 calendar days" in q["quote"] for q in item["proof_quotes"])
    assert any(row["item"] == item["item"] for row in client.get("/api/items").json()["items"])


def test_voice_upload_sample_transcript_creates_item(tmp_path):
    client, _, csrf = _owner(tmp_path)
    data = _upload(client, csrf).json()
    assert data["transcript"] == SAMPLE_TRANSCRIPT and data["item"]["company"] == "Acme Cloud."


def test_voice_upload_validation_and_auth(tmp_path):
    client, app, csrf = _owner(tmp_path)
    assert _upload(client, {}).status_code == 403
    assert _upload(client, csrf, name="notes.txt").status_code == 400
    assert _upload(client, csrf, data=b"").status_code == 400
    assert _upload(client, csrf, data=b"x" * (MAX_DOCUMENT_BYTES + 1)).status_code == 413
    assert client.post("/api/voice/upload", content=b"raw", headers=csrf).status_code == 400
    app.state.settings.feature_deepgram = False
    assert _upload(client, csrf).status_code == 503
    anonymous, _, _ = build(tmp_path / "anon")
    assert _upload(anonymous, {}).status_code == 401


def test_briefing_audio_routes(tmp_path):
    client, app, _ = _owner(tmp_path)
    for path in ("/api/briefing/audio", "/api/demo/briefing/audio"):
        response = client.get(path)
        assert response.status_code == 200 and response.content[:4] == b"RIFF"
        assert response.headers["content-type"] == "audio/wav"
        assert response.headers["x-cancelby-audio-mode"] == "local_fallback"
        assert response.headers["x-cancelby-provider"] == "deepgram"
        assert response.headers["cache-control"] == "no-store"
    anonymous, _, _ = build(tmp_path / "anon")
    assert anonymous.get("/api/briefing/audio").status_code == 401
    assert anonymous.get("/api/demo/briefing/audio").status_code == 200
    app.state.settings.feature_deepgram = False
    assert client.get("/api/briefing/audio").status_code == 503
    assert client.get("/api/demo/briefing/audio").status_code == 503


def test_live_briefing_speaks_owner_deadlines(tmp_path):
    client, app, _ = _owner(tmp_path)
    http, seen = _recorder(content=b"ID3-mp3")
    app.state.deepgram = DeepgramConnector(BASE, client=http)
    response = client.get("/api/briefing/audio")
    assert response.content == b"ID3-mp3" and response.headers["x-cancelby-audio-mode"] == "live_deepgram"
    spoken = json.loads(seen[0].content)["text"]
    assert "Ember Vale Demo Ltd.: cancel by January 16, 2027" in spoken
    assert "Live Deepgram" in client.get("/").text


def test_pages_render_voice_controls(tmp_path):
    client, _, _ = _owner(tmp_path)
    dashboard, demo = client.get("/").text, client.get("/demo").text
    assert 'id="voice-file"' in dashboard and 'data-briefing-url="/api/briefing/audio"' in dashboard
    assert "Play Daily Briefing" in dashboard and "<audio" in dashboard
    assert 'id="voice-file"' not in demo and 'data-briefing-url="/api/demo/briefing/audio"' in demo
    assert "Play Daily Briefing" in demo and "Local Fallback" in demo
    assert "media-src 'self' blob:" in client.get("/demo").headers["content-security-policy"]
