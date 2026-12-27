"""Synthetic unit tests for the non-contract guard and Smart Agent /demo showcase."""

from pathlib import Path

from fastapi.testclient import TestClient

from cancelby_core.analysis.doc_guard import classify_document
from cancelby_core.settings import CoreSettings
from cancelby_core.web.app import create_app

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"


def test_doc_guard_blocks_obvious_payment_receipt():
    receipt = (
        "Receipt #sample-receipt\n"
        "Sample Office Supply - One-time purchase\n"
        "Subtotal: $420.00 | Tax Total: $30.00 | Amount Paid: $450.00\n"
        "Paid in full. Thank you for your payment."
    )
    result = classify_document(receipt)
    assert result["is_non_contract"] is True
    assert result["doc_type"] == "invoice_or_receipt"
    assert len(result["signals"]) >= 2


def test_doc_guard_allows_subscription_contract_and_verified_claims():
    contract = "Invoice #sample-invoice: Annual subscription auto-renews unless canceled with 30 days notice."
    assert classify_document(contract)["is_non_contract"] is False
    claimed = classify_document("Receipt #sample-receipt Paid in full.", verified_claims=[{"status": "verified"}])
    assert claimed["is_non_contract"] is False
    hostile = classify_document("Receipt #sample-receipt Paid in full.", injection_flags=["override"])
    assert hostile["is_non_contract"] is False


def test_smart_agent_demo_endpoint_and_page(tmp_path):
    settings = CoreSettings(data_dir=tmp_path, fixtures_dir=FIXTURES)
    client = TestClient(create_app(settings=settings))

    api = client.get("/api/demo/smart-agent")
    assert api.status_code == 200
    body = api.json()
    assert len(body["deadlines"]) == 2
    assert body["deadlines"][0]["id"] == "pilot_opt_out"
    assert body["deadlines"][1]["id"] == "annual_renewal_notice"
    assert "Analytics Add-On" in body["conditional_question"]["question"]
    assert body["non_contract_guard"]["is_non_contract"] is True
    assert len(body["reader_ocr"]["capabilities"]) == 3

    page = client.get("/demo")
    assert page.status_code == 200
    assert page.text.count('id="smart-agent"') == 1
    assert "Smart Agent Capabilities" in page.text
    assert "Two Deadlines Caught on One Contract" in page.text
    assert "Targeted Confirmation Question" in page.text
    assert "Non-Contract Guard" in page.text
    assert "WorkOS AuthKit" in page.text
