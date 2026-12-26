"""RFC 5545 calendar output: escaping, folding, CRLF, deterministic UIDs, all-day events, alarms, eligibility."""

from datetime import date, datetime, timezone
from urllib.parse import parse_qs, urlsplit

from cancelby_core.calendar_feed import entries, ics_events
from cancelby_core.calendar_feed.google_link import google_calendar_url
from cancelby_core.calendar_feed.ics_text import escape_text, fold, serialize
from cancelby_core.pipeline import runs, state
from core_support import by_source, make_agent

NOW = datetime(2027, 1, 9, 12, 0, tzinfo=timezone.utc)


def _entry(**over):
    base = {"item_id": "ITEM-ABC", "company": "Acme, Inc.; Ltd", "date": date(2027, 1, 16),
            "renewal_date": "2027-02-15", "quotes": ["Notice: 30 days, before; renewal\\end"],
            "source": "a.txt", "decision_label": "Not decided", "updated_at": "2027-01-09T08:00:00Z"}
    return {**base, **over}


def _unfold(text):
    return text.replace("\r\n ", "")


def _agent(tmp_path, ids=("F05", "F11", "F14"), ocr=True):
    agent = make_agent(tmp_path, list(ids), as_of="2027-01-09", ocr=ocr)
    runs.box_sync(agent)
    return agent


def test_escape_text_handles_backslash_semicolon_comma_and_newlines():
    assert escape_text("a\\b;c,d\r\ne\rf\ng") == "a\\\\b\\;c\\,d\\ne\\nf\\ng"
    assert escape_text(None) == ""


def test_fold_keeps_lines_within_75_octets_without_splitting_utf8():
    line = "DESCRIPTION:" + "“é”" * 60
    folded = fold(line)
    for physical in folded.split("\r\n"):
        assert len(physical.encode("utf-8")) <= 75
    assert folded.replace("\r\n ", "") == line
    folded.encode("utf-8").decode("utf-8")  # every chunk boundary is a character boundary


def test_serialize_uses_crlf_only():
    text = serialize(["BEGIN:VCALENDAR", "END:VCALENDAR"])
    assert text == "BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n"


def test_event_is_all_day_with_exclusive_end_alarms_and_deterministic_uid():
    text = ics_events.calendar([_entry()], NOW)
    flat = _unfold(text)
    assert text.startswith("BEGIN:VCALENDAR\r\nVERSION:2.0\r\n") and text.endswith("END:VCALENDAR\r\n")
    assert "\n" not in text.replace("\r\n", "")
    assert "UID:cancelby-ITEM-ABC@cancelby.local\r\n" in flat
    assert "DTSTART;VALUE=DATE:20270116\r\n" in flat and "DTEND;VALUE=DATE:20270117\r\n" in flat
    assert "DTSTAMP:20270109T080000Z" in flat
    assert flat.count("BEGIN:VALARM") == 2 and "TRIGGER:-P3D" in flat and "TRIGGER:-P1D" in flat
    assert "SUMMARY:Cancel-By: Acme\\, Inc.\\; Ltd\r\n" in flat
    assert "Notice: 30 days\\, before\\; renewal\\\\end" in flat
    assert "Renewal date: 2027-02-15" in flat
    assert ics_events.calendar([_entry()], NOW) == text  # deterministic output


def test_month_end_and_year_end_dates_roll_dtend_correctly():
    flat = _unfold(ics_events.calendar([_entry(date=date(2027, 12, 31))], NOW))
    assert "DTEND;VALUE=DATE:20280101" in flat
    flat = _unfold(ics_events.calendar([_entry(date=date(2028, 2, 28))], NOW))
    assert "DTEND;VALUE=DATE:20280229" in flat


def test_missing_renewal_date_is_stated_honestly():
    assert "Renewal date: not stated in the document" in ics_events.description(_entry(renewal_date=None))


def test_google_calendar_link_is_a_template_with_all_day_dates():
    url = google_calendar_url(_entry())
    parts = urlsplit(url)
    assert url.startswith("https://calendar.google.com/calendar/render?action=TEMPLATE&")
    query = parse_qs(parts.query)
    assert query["action"] == ["TEMPLATE"] and query["dates"] == ["20270116/20270117"]
    assert query["text"] == ["Cancel-By: Acme, Inc.; Ltd"]
    assert "Notice: 30 days, before; renewal\\end" in query["details"][0]
    assert " " not in url and "\n" not in url


def test_google_link_details_are_bounded():
    url = google_calendar_url(_entry(quotes=["x" * 5000]))
    assert len(parse_qs(urlsplit(url).query)["details"][0]) <= 1500


def test_verified_items_are_included_and_unresolved_or_ocr_pending_excluded(tmp_path):
    agent = _agent(tmp_path)
    found = {e["item_id"]: e for e in entries.all_entries(agent)}
    f05, f11, f14 = (by_source(agent, p) for p in ("F05", "F11", "F14"))
    assert set(found) == {f05["id"]}
    assert f11["result"]["deadline"] == "assumption"
    assert f14["result"]["fields"].get("review_required") is True
    entry = found[f05["id"]]
    assert entry["date"] == date(2027, 1, 16) and entry["renewal_date"] == "2027-02-15"
    assert "The next renewal date is 2027-02-15." in entry["quotes"]


def test_keep_decision_removes_the_event_and_plan_to_cancel_keeps_it(tmp_path):
    agent = _agent(tmp_path, ids=("F05",))
    item = by_source(agent, "F05")["id"]
    agent.items.set_decision(item, "plan_to_cancel", 0)
    assert entries.item_entry(agent, item)["decision_label"] == "Plan to cancel"
    agent.items.set_decision(item, "keep", 1)
    assert entries.item_entry(agent, item) is None and entries.all_entries(agent) == []
    assert "BEGIN:VEVENT" not in ics_events.calendar(entries.all_entries(agent), NOW)


def test_confirmed_ocr_item_joins_the_calendar_only_after_confirmation(tmp_path):
    agent = _agent(tmp_path, ids=("F14",))
    item = by_source(agent, "F14")
    assert item["result"]["evidence"] == "unchecked" and entries.item_entry(agent, item["id"]) is None
    artifact = agent.evidence.latest_artifact(item["document_id"])
    state.confirm_review(agent, item["id"], artifact["artifact_sha256"])
    confirmed = entries.item_entry(agent, item["id"])
    assert confirmed is not None
    assert confirmed["date"].isoformat() == agent.items.item(item["id"])["result"]["date"]
    state.confirm_review(agent, item["id"], artifact["artifact_sha256"], confirm=False)
    assert entries.item_entry(agent, item["id"]) is None


def test_uid_is_stable_across_recomputes(tmp_path):
    agent = _agent(tmp_path, ids=("F05",))
    first = ics_events.uid(entries.all_entries(agent)[0]["item_id"])
    state.recompute(agent)
    assert ics_events.uid(entries.all_entries(agent)[0]["item_id"]) == first
