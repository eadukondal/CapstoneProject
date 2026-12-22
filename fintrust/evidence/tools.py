"""Approved, read-only evidence tools used by both agent runtimes.

Every tool returns an ``EvidenceItem`` with a stable evidence_id so the
report and audit log can cite exactly which record was inspected. Tools
raise ``ToolUnavailableError`` on outage and ``EvidenceNotFoundError``
when the record does not exist — the agent layer converts both into
``missing_evidence`` entries rather than failing silently.
"""
from __future__ import annotations

from . import store
from ..schemas import EvidenceItem


def get_transaction_details(transaction_id: str) -> EvidenceItem:
    """Tool 1 — transaction record (amount, channel, merchant, status)."""
    txn = store.get("transactions", transaction_id)
    return EvidenceItem(
        evidence_id=f"EV-{transaction_id}",
        source_tool="get_transaction_details",
        kind="transaction",
        summary=(
            f"{txn['currency']} {txn['amount']:,.0f} {txn['channel']} payment to "
            f"{txn['merchant_or_beneficiary']} at {txn['transaction_location']} "
            f"on {txn['timestamp']} (status={txn['status']})"
        ),
        data=txn,
    )


def get_device_signals(transaction_id: str) -> EvidenceItem:
    """Tool 2 — device recognition for the transaction's device."""
    txn = store.get("transactions", transaction_id)
    device = store.get("devices", txn["device_id"])
    return EvidenceItem(
        evidence_id=f"EV-{device['device_id']}",
        source_tool="get_device_signals",
        kind="device",
        summary=(
            f"Device {device['device_id']} "
            f"{'RECOGNIZED' if device['recognized'] else 'UNRECOGNIZED'} "
            f"(first_seen={device['first_seen']})"
        ),
        data=device,
    )


def get_auth_evidence(transaction_id: str) -> EvidenceItem:
    """Tool 3 — authentication session evidence for the transaction."""
    txn = store.get("transactions", transaction_id)
    auth = store.get("auth_sessions", txn["auth_session_id"])
    return EvidenceItem(
        evidence_id=f"EV-{auth['auth_session_id']}",
        source_tool="get_auth_evidence",
        kind="authentication",
        summary=(
            f"Auth session {auth['auth_session_id']} status={auth['status']} "
            f"(otp_verified={auth['otp_verified']}, "
            f"biometric={auth['biometric_verified']})"
        ),
        data=auth,
    )


def get_customer_history(customer_id: str) -> EvidenceItem:
    """Tool 4 — customer profile, prior disputes, confirmations."""
    cust = store.get("customers", customer_id)
    disputes = cust.get("prior_disputes", [])
    return EvidenceItem(
        evidence_id=f"EV-{customer_id}",
        source_tool="get_customer_history",
        kind="customer_history",
        summary=(
            f"Customer {customer_id} home={cust['home_city']}, "
            f"tenure={cust['tenure_years']}y, "
            f"avg_txn={cust['avg_transaction_amount']:,.0f}, "
            f"prior_disputes={len(disputes)}"
        ),
        data=cust,
    )


def get_location_signals(transaction_id: str) -> EvidenceItem:
    """Tool 5 — reconciles transaction location vs customer home city."""
    txn = store.get("transactions", transaction_id)
    cust = store.get("customers", txn["customer_id"])
    mismatch = txn["transaction_location"].lower() != cust["home_city"].lower()
    return EvidenceItem(
        evidence_id=f"EV-LOC-{transaction_id}",
        source_tool="get_location_signals",
        kind="location",
        summary=(
            f"Transaction location={txn['transaction_location']} vs customer "
            f"home={cust['home_city']} -> "
            f"{'GEO-MISMATCH' if mismatch else 'MATCH'}"
        ),
        data={
            "transaction_location": txn["transaction_location"],
            "customer_home_location": cust["home_city"],
            "geo_mismatch": mismatch,
        },
    )
