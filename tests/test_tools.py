"""Approved evidence tools — functionality and failure semantics."""
import pytest

from fintrust.evidence import store, tools
from fintrust.schemas import EvidenceNotFoundError, ToolUnavailableError


def test_transaction_details_returns_evidence():
    ev = tools.get_transaction_details("TXN-98765")
    assert ev.evidence_id == "EV-TXN-98765"
    assert ev.data["amount"] == 45000.0
    assert ev.data["merchant_or_beneficiary"].startswith("DigiGadgets")
    assert "Mumbai" in ev.summary


def test_device_signals_flags_unrecognized():
    ev = tools.get_device_signals("TXN-98765")
    assert ev.data["recognized"] is False
    assert "UNRECOGNIZED" in ev.summary


def test_auth_evidence_unconfirmed():
    ev = tools.get_auth_evidence("TXN-98765")
    assert ev.data["status"] == "unconfirmed"
    assert ev.data["otp_issued"] is True
    assert ev.data["otp_verified"] is False


def test_customer_history_prior_disputes():
    ev = tools.get_customer_history("CUST-1024")
    assert ev.data["home_city"] == "Bengaluru"
    assert len(ev.data["prior_disputes"]) == 1


def test_location_signals_geo_mismatch():
    ev = tools.get_location_signals("TXN-98765")
    assert ev.data["geo_mismatch"] is True
    assert ev.data["transaction_location"] == "Mumbai"
    assert ev.data["customer_home_location"] == "Bengaluru"


def test_location_match_for_low_risk_txn():
    ev = tools.get_location_signals("TXN-77001")
    assert ev.data["geo_mismatch"] is False


def test_missing_record_raises_not_found():
    with pytest.raises(EvidenceNotFoundError):
        tools.get_transaction_details("TXN-DOES-NOT-EXIST")


def test_outage_raises_tool_unavailable():
    store.simulate_outage("devices", True)
    with pytest.raises(ToolUnavailableError):
        tools.get_device_signals("TXN-98765")
