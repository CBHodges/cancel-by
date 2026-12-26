"""Email ingestion: .eml parsing, attachment quarantine routing, body handling, limits and deduplication."""

from cancelby_core.calendar_feed import entries
from cancelby_core.inbox import email_ingest
from cancelby_core.inbox.email_parse import ParsedEmail, Attachment, parse_eml, safe_filename
from cancelby_core.inbox.html_text import html_to_text
from cancelby_core.pipeline import intake, runs
from cancelby_core.settings import MAX_DOCUMENT_BYTES
from core_support import FILES, FIXTURES, make_agent
from inbox_support import JPEG, PNG, RecordingReader, fixture_bytes, fixture_text, make_email
from web_support import build, login

PDF = ("contract.pdf", "application", "pdf")


def _agent(tmp_path):
    reader = RecordingReader(tmp_path / "q")
    return make_agent(tmp_path, [], as_of="2027-01-09", reader=reader), reader


def _upload(agent, data, name="mail.eml"):
    return runs.upload(agent, data, name)[0]


def test_parse_extracts_headers_plain_body_and_supported_attachments():
    raw = make_email(body="Hello there", html="<p>Hello <b>there</b></p>", subject="Plan renewal",
                     attachments=[(*PDF, b"%PDF-1.4 x"), ("scan.png", "image", "png", PNG),
                                  ("photo.jpeg", "image", "jpeg", JPEG), ("terms.txt", "text", "plain", b"T"),
                                  ("sheet.xlsx", "application", "vnd.ms-excel", b"PK")])
    parsed = parse_eml(raw)
    assert parsed.subject == "Plan renewal" and parsed.sender == "Billing <b@x.test>"
    assert parsed.text.strip() == "Hello there" and parsed.html_text == "Hello there"
    assert [a.filename for a in parsed.attachments] == ["contract.pdf", "scan.png", "photo.jpeg", "terms.txt"]
    assert parsed.attachments[0].data == b"%PDF-1.4 x" and parsed.raw == raw
    assert parsed.skipped == [{"name": "sheet.xlsx", "reason": "unsupported"}]


def test_inline_images_are_skipped_and_unsafe_names_cleaned():
    parsed = parse_eml(make_email(body="x", attachments=[("logo.png", "image", "png", PNG, "inline")]))
    assert parsed.attachments == [] and parsed.skipped[0]["reason"] == "inline_image"
    assert safe_filename("../../etc/evil.pdf", "application/pdf", 1) == "evil.pdf"
    assert safe_filename("C:\\x\\a\x00b.txt", "text/plain", 1) == "ab.txt"
    assert safe_filename("", "application/pdf", 3) == "attachment-3.pdf"
    assert safe_filename("run.exe", "application/octet-stream", 1) is None


def test_html_fallback_strips_markup_scripts_and_entities():
    text = html_to_text("<html><head><style>p{}</style><script>alert(1)</script></head><body>"
                        "<p>Renews&nbsp;on <b>2027-02-15</b> &amp; more</p><div>Line two</div></body></html>")
    assert text == "Renews on 2027-02-15 & more\n\nLine two"
    assert "alert" not in text and "<" not in text


def test_attachment_goes_through_quarantine_and_cover_note_body_is_skipped(tmp_path):
    agent, reader = _agent(tmp_path)
    raw = make_email(body="Hi, please see the attached contract. Thanks!",
                     attachments=[(*PDF, fixture_bytes("F02_annual_contract.pdf"))])
    outcome = _upload(agent, raw)
    assert outcome["status"] == "ingested" and [d["file"] for d in outcome["documents"]] == ["contract.pdf"]
    assert reader.media == ["application/pdf"] and reader.resets == reader.calls == 1
    items = agent.items.items()
    assert len(items) == 1 and items[0]["result"]["evidence"] == "verified"
    steps = [e["step"] for e in agent.ops.events(agent.ops.latest_run_id())]
    assert "email_parse" in steps and "checkpoint_wipe" in steps


def test_every_attachment_type_is_routed_to_the_reader(tmp_path):
    agent, reader = _agent(tmp_path)
    raw = make_email(body="See attached.", attachments=[(*PDF, b"%PDF-1.4\n%%EOF"), ("a.png", "image", "png", PNG),
                                                        ("b.jpg", "image", "jpeg", JPEG),
                                                        ("c.txt", "text", "plain", b"plain words")])
    _upload(agent, raw)
    assert reader.media == ["application/pdf", "image/png", "image/jpeg", "text/plain"]
    assert reader.resets == 4


def test_body_with_contract_terms_is_read_alongside_attachments(tmp_path):
    agent, reader = _agent(tmp_path)
    raw = make_email(body=fixture_text("F05_thirty_days.txt"),
                     attachments=[(*PDF, fixture_bytes("F02_annual_contract.pdf"))])
    outcome = _upload(agent, raw, "two.eml")
    assert [d["file"] for d in outcome["documents"]] == ["contract.pdf", "two.eml"]
    assert reader.media == ["application/pdf", "message/rfc822"]
    assert {e["date"].isoformat() for e in entries.all_entries(agent)} == {"2027-01-16", "2027-08-01"}


def test_body_only_plain_email_produces_a_calendar_item(tmp_path):
    agent, reader = _agent(tmp_path)
    raw = make_email(body=fixture_text("F05_thirty_days.txt"))
    outcome = _upload(agent, raw, "renewal.eml")
    assert outcome["status"] == "ingested" and reader.media == ["message/rfc822"]
    assert agent.items.items()[0]["id"] == intake.item_id(intake.sha256(raw))
    assert [e["date"].isoformat() for e in entries.all_entries(agent)] == ["2027-01-16"]


def test_html_only_body_is_quarantined_as_text_and_dated(tmp_path):
    agent, reader = _agent(tmp_path)
    html = "<p>" + fixture_text("F05_thirty_days.txt").replace("\n", "<br>") + "</p>"
    outcome = _upload(agent, make_email(html=html, subject="Renewal"), "renewal.eml")
    assert outcome["documents"][0]["file"] == "renewal (email body).txt" and reader.media == ["text/plain"]
    assert [e["date"].isoformat() for e in entries.all_entries(agent)] == ["2027-01-16"]


def test_duplicate_email_upload_creates_no_new_items(tmp_path):
    agent, reader = _agent(tmp_path)
    raw = make_email(body="see attached", attachments=[(*PDF, fixture_bytes("F02_annual_contract.pdf"))])
    _upload(agent, raw)
    again = _upload(agent, raw, "copy.eml")
    assert again["status"] == "duplicate" and len(agent.items.items()) == 1 and reader.calls == 1


def test_fixture_emails_keep_their_original_identity(tmp_path):
    agent = make_agent(tmp_path, ["F03", "F12"], as_of="2027-01-01")
    runs.box_sync(agent)
    expected = {intake.item_id(intake.sha256((FIXTURES / FILES[f]).read_bytes())) for f in ("F03", "F12")}
    assert {i["id"] for i in agent.items.items()} == expected


def test_oversized_attachment_is_rejected_and_body_still_read(tmp_path):
    agent, reader = _agent(tmp_path)
    parsed = ParsedEmail(subject="Big", text="Hello", raw=None,
                         attachments=[Attachment("big.pdf", "application/pdf", b"%PDF-" + b"0" * MAX_DOCUMENT_BYTES)])
    tl = agent.timeline()
    outcome = email_ingest.ingest_email(agent, parsed, "upload", "big.eml", "big.eml", tl)
    assert outcome["documents"][0]["reason"] == "too_large" and outcome["documents"][1]["body"] is True
    assert reader.media == ["text/plain"]


def test_oversized_and_disguised_eml_uploads_are_refused(tmp_path):
    client, app, creds = build(tmp_path, ids=(), sync=False)
    csrf = login(client, creds)
    big = client.post("/api/uploads", content=b"x" * (MAX_DOCUMENT_BYTES + 1),
                      headers={**csrf, "X-Filename": "big.eml"})
    assert big.status_code == 413
    fake = client.post("/api/uploads", content=b"%PDF-1.4 not mail", headers={**csrf, "X-Filename": "m.eml"})
    assert fake.json()["outcome"] == {"status": "rejected", "reason": "media_mismatch"}


def test_eml_upload_through_web_requires_csrf_and_reports_documents(tmp_path):
    client, app, creds = build(tmp_path, ids=(), as_of="2027-01-09", sync=False)
    raw = make_email(body=fixture_text("F05_thirty_days.txt"))
    assert client.post("/api/uploads", content=raw, headers={"X-Filename": "m.eml"}).status_code == 401
    csrf = login(client, creds)
    body = client.post("/api/uploads", content=raw, headers={**csrf, "X-Filename": "m.eml"}).json()
    assert body["outcome"]["email"] is True and body["outcome"]["status"] == "ingested"
    assert any(r["calendar"] for r in client.get("/api/items").json()["items"])


def test_blank_email_is_reported_unreadable_not_dropped(tmp_path):
    agent, reader = _agent(tmp_path)
    outcome = _upload(agent, make_email(body="   "), "blank.eml")
    assert outcome["status"] == "ingested" and reader.media == ["message/rfc822"]
    assert agent.items.items()[0]["result"]["evidence"] == "unreadable"
