"""Notifier adapters and wiring: live connectors not connected, settings, automation spec, CLI, boundaries."""

import json
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from cancelby_notifier.box_log import SpritesBoxLogConnector
from cancelby_notifier.calendar_events import SpritesCalendarConnector
from cancelby_notifier.cli import build_adapters, parse_now
from cancelby_notifier.core_client import CoreProjectionClient
from cancelby_notifier.errors import NotConnectedError
from cancelby_notifier.gmail import SpritesGmailConnector
from cancelby_notifier.settings import from_env
from notifier_support import OWNER

NOTIFIER = Path(__file__).resolve().parents[2] / "sprites" / "notifier"


def _refusing_client():
    def handler(request):
        raise AssertionError("network must not be used")
    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.mark.parametrize("call", [
    lambda c: SpritesGmailConnector(OWNER, base_url="", client=c).send(
        to=OWNER, subject="s", body="b", delivery_key="k"),
    lambda c: SpritesGmailConnector(OWNER, base_url="", client=c).find_sent("k"),
    lambda c: SpritesCalendarConnector("cal", base_url="", client=c).find("cancelby-X"),
    lambda c: SpritesCalendarConnector("cal", base_url="", client=c).create(
        event_key="k", title="t", date="2027-01-16", description="d"),
    lambda c: SpritesBoxLogConnector(base_url="", client=c).write("n.json", {}),
    lambda c: CoreProjectionClient(base_url="", token="", client=c).report({}),
])
def test_unconfigured_live_connectors_raise_not_connected(call):
    with pytest.raises(NotConnectedError):
        call(_refusing_client())


def test_live_gmail_payload_is_owner_only():
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"id": "m1"})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    gmail = SpritesGmailConnector(OWNER, base_url="https://connector.invalid", client=client)
    assert gmail.send(to=OWNER, subject="s", body="b", delivery_key="2027-01-09:X:gmail") == "m1"
    assert seen[0]["to"] == [OWNER] and "cc" not in seen[0] and "bcc" not in seen[0]


def test_live_calendar_create_has_no_attendees():
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"id": "e1"})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    cal = SpritesCalendarConnector("cal", base_url="https://connector.invalid", client=client)
    cal.create(event_key="cancelby-X", title="t", date="2027-01-16", description="d")
    assert seen[0]["attendees"] == [] and seen[0]["sendUpdates"] == "none"


def test_core_client_sends_bearer_and_hides_token():
    seen = []
    secret_value = "t" + "0" * 7

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"ok": True})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    core = CoreProjectionClient(base_url="https://core.invalid", token=secret_value, client=client)
    from datetime import date
    core.fetch_projection(date(2027, 1, 9))
    assert seen[0].headers["Authorization"].endswith(secret_value)
    assert seen[0].url.params["logical_day"] == "2027-01-09"
    assert secret_value not in repr(core)


def test_settings_defaults_off(tmp_path):
    settings = from_env({"CANCELBY_DATA_DIR": str(tmp_path)})
    assert settings.feature_gmail is False and settings.feature_calendar is False
    assert settings.owner_demo_email is None and (settings.contracts_dir / "reminders.schema.json").is_file()


def test_settings_flags_on(tmp_path):
    settings = from_env({"CANCELBY_DATA_DIR": str(tmp_path), "FEATURE_GMAIL": "true", "FEATURE_CALENDAR": "1",
                         "CANCELBY_OWNER_DEMO_EMAIL": OWNER, "CANCELBY_DEMO_CALENDAR_ID": "cal"})
    assert settings.feature_gmail and settings.feature_calendar and settings.calendar_id == "cal"


def test_automation_spec():
    spec = json.loads((NOTIFIER / "automation.json").read_text(encoding="utf-8"))
    assert spec["schedule"] == "0 8 * * *" and spec["timezone"] == "America/New_York"
    assert spec["sleep_if_woken"] is True and spec["action"] == "exec"
    assert spec["command"][:4] == ["python", "-m", "cancelby_notifier", "run"]
    assert "--woken-by-schedule" in spec["command"]


def test_local_mode_uses_simulated_adapters(tmp_path):
    gmail, calendar, box_log = build_adapters(from_env({"CANCELBY_DATA_DIR": str(tmp_path)}), "local")
    assert type(gmail).__name__ == "LocalSimulatedGmail" and box_log.simulated is True


def test_live_mode_uses_connectors(tmp_path):
    gmail, calendar, box_log = build_adapters(from_env({"CANCELBY_DATA_DIR": str(tmp_path)}), "live")
    assert gmail.simulated is False and calendar.simulated is False and box_log.simulated is False


def test_parse_now_requires_offset():
    assert parse_now("2027-01-09T13:00:00Z").utcoffset().total_seconds() == 0
    with pytest.raises(SystemExit):
        parse_now("2027-01-09T13:00:00")


def test_cli_fails_closed_without_core(tmp_path):
    env = {"CANCELBY_DATA_DIR": str(tmp_path), "CANCELBY_MODE": "local", "PATH": "",
           "SYSTEMROOT": __import__("os").environ.get("SYSTEMROOT", ""), "PYTHONPATH": str(NOTIFIER)}
    result = subprocess.run([sys.executable, "-m", "cancelby_notifier", "run", "--now", "2027-01-09T13:00:00Z"],
                            capture_output=True, text=True, env=env, timeout=60)
    summary = json.loads(result.stdout)
    assert result.returncode == 1 and summary["status"] == "failed" and summary["reason"] == "core_not_connected"


def test_notifier_imports_stay_inside_boundary():
    forbidden = ("fitz", "pypdf", "PIL", "pytesseract", "pdfminer", "google", "vertexai",
                 "cancelby_core", "cancelby_reader")
    for path in (NOTIFIER / "cancelby_notifier").glob("*.py"):
        text = path.read_text(encoding="utf-8")
        for name in forbidden:
            assert f"import {name}" not in text and f"from {name}" not in text, (path.name, name)


def test_live_calendar_all_day_end_is_exclusive_next_day():
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"id": "e1"})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    cal = SpritesCalendarConnector("cal", base_url="https://connector.invalid", client=client)
    cal.create(event_key="cancelby-X", title="t", date="2027-12-31", description="d")
    cal.update("e1", date="2027-02-28", active=True)
    assert seen[0]["start"] == {"date": "2027-12-31"} and seen[0]["end"] == {"date": "2028-01-01"}
    assert seen[1]["start"] == {"date": "2027-02-28"} and seen[1]["end"] == {"date": "2027-03-01"}
