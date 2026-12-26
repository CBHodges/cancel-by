"""T_MAIL: owner-only Gmail, 0-7 day/overdue window, Keep suppression, dedup and reconciliation."""

import pytest

from cancelby_notifier.errors import RecipientNotAllowedError
from cancelby_notifier.gmail import LocalSimulatedGmail, check_recipient, compose
from notifier_support import OWNER, Harness, et, item


@pytest.mark.parametrize("deadline, days, eligible", [
    ("2027-01-17", 8, False), ("2027-01-16", 7, True), ("2027-01-09", 0, True), ("2027-01-08", -1, True),
])
def test_eligible_days(tmp_path, deadline, days, eligible):
    h = Harness(tmp_path)
    h.items = [item(deadline=deadline)]
    record = h.run(et(2027, 1, 9))
    assert record["reminders"][0]["days_remaining"] == days
    assert record["messages_sent"] == int(eligible)
    assert len(h.gmail.messages()) == int(eligible)


def test_eligible_day_set_is_7_0_minus1(tmp_path):
    h = Harness(tmp_path)
    h.items = [item(f"ITEM-{d + 10}", deadline=f"2027-01-{9 + d:02d}") for d in (8, 7, 0)] + \
              [item("ITEM-9", deadline="2027-01-08")]
    record = h.run(et(2027, 1, 9))
    sent = sorted(r["days_remaining"] for r in record["reminders"] if r["mail_eligible"])
    assert sent == [-1, 0, 7]


def test_keep_suppresses_mail(tmp_path):
    h = Harness(tmp_path)
    h.items = [item(decision="keep")]
    record = h.run(et(2027, 1, 9))
    assert record["messages_sent"] == 0 and h.gmail.messages() == []


def test_deactivate_operation_suppresses_mail(tmp_path):
    h = Harness(tmp_path)
    h.items = [item(operation="deactivate")]
    assert h.run(et(2027, 1, 9))["messages_sent"] == 0


def test_plan_to_cancel_still_reminded(tmp_path):
    h = Harness(tmp_path)
    h.items = [item(decision="plan_to_cancel")]
    assert h.run(et(2027, 1, 9))["messages_sent"] == 1


def test_only_owner_receives_mail(tmp_path):
    h = Harness(tmp_path)
    h.items = [item("A-1"), item("B-2", deadline="2027-01-10")]
    h.run(et(2027, 1, 9))
    assert {m["to"] for m in h.gmail.messages()} == {OWNER}
    assert all(m["simulated"] for m in h.gmail.messages())


@pytest.mark.parametrize("to", ["vendor@example.invalid", OWNER + ",vendor@example.invalid",
                                OWNER + "\r\nBcc: vendor@example.invalid", "", None])
def test_recipient_injection_rejected(tmp_path, to):
    gmail = LocalSimulatedGmail(tmp_path / "o.json", OWNER)
    with pytest.raises(RecipientNotAllowedError):
        gmail.send(to=to, subject="s", body="b", delivery_key="k")
    assert gmail.messages() == []


def test_no_owner_configured_rejects_everything():
    with pytest.raises(RecipientNotAllowedError):
        check_recipient(OWNER, None)


def test_body_has_no_document_free_text():
    subject, body = compose("EMBER-DAYS-05", "2027-01-16", 7, "https://cancelby.example.invalid/")
    assert "EMBER-DAYS-05" in subject and "2027-01-16" in body and "7 day(s) left" in body
    assert body.count("\n") == 4


def test_overdue_wording():
    assert "overdue by 1 day(s)" in compose("X-1", "2027-01-08", -1, "u")[1]


def test_same_day_rerun_sends_no_duplicate(tmp_path):
    h = Harness(tmp_path)
    h.run(et(2027, 1, 9))
    h.store.finish_run("morning-check:2027-01-09", "failed", "x", {})  # force a retry of the same day
    record = h.run(et(2027, 1, 9, 9))
    assert record["gmail_deliveries"][0]["status"] == "duplicate_suppressed"
    assert len(h.gmail.messages()) == 1


class _Flaky(LocalSimulatedGmail):
    """Sends, then raises as if the connection dropped before the response arrived."""

    def send(self, **kwargs):
        super().send(**kwargs)
        raise TimeoutError("response lost")


def test_ambiguous_send_reconciled_before_retry(tmp_path):
    h = Harness(tmp_path)
    flaky = _Flaky(tmp_path / "outbox.json", OWNER)
    first = h.run(et(2027, 1, 9), gmail=flaky)
    assert first["gmail_deliveries"][0]["status"] == "unknown"
    h.store.finish_run("morning-check:2027-01-09", "failed", "x", {})
    second = h.run(et(2027, 1, 9, 9))
    assert second["gmail_deliveries"][0]["status"] == "sent"
    assert len(h.gmail.messages()) == 1  # reconciled, not resent


def test_unknown_outcome_with_failed_reconcile_does_not_resend(tmp_path):
    h = Harness(tmp_path)
    h.run(et(2027, 1, 9), gmail=_Flaky(tmp_path / "outbox.json", OWNER))

    class _Blind(LocalSimulatedGmail):
        def find_sent(self, delivery_key):
            raise ConnectionError("search unavailable")

    h.store.finish_run("morning-check:2027-01-09", "failed", "x", {})
    record = h.run(et(2027, 1, 9, 9), gmail=_Blind(tmp_path / "outbox.json", OWNER))
    assert record["gmail_deliveries"][0]["status"] == "unknown"
    assert len(h.gmail.messages()) == 1


def test_gmail_flag_off_records_disabled(tmp_path):
    h = Harness(tmp_path, gmail=False)
    record = h.run(et(2027, 1, 9))
    assert record["status"] == "completed"
    assert record["gmail_deliveries"][0]["error"] == "disabled" and h.gmail.messages() == []


def test_missing_owner_address_records_not_connected(tmp_path):
    h = Harness(tmp_path, owner=None)
    record = h.run(et(2027, 1, 9))
    assert record["status"] == "completed"
    assert record["gmail_deliveries"][0]["error"] == "not_connected"


def test_gmail_delivery_records_are_separate_and_keyed(tmp_path):
    h = Harness(tmp_path)
    h.run(et(2027, 1, 9))
    rows = h.store.gmail_deliveries()
    assert [r["delivery_key"] for r in rows] == ["2027-01-09:EMBER-DAYS-05:gmail"]
    assert rows[0]["recipient"] == OWNER
    assert all(r["event_key"] == "cancelby-EMBER-DAYS-05" for r in h.store.calendar_deliveries())
