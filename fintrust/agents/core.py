"""Shared specialist-agent logic.

Both orchestration runtimes (LangGraph and Google ADK) call these same
functions, which is what makes cross-runtime parity meaningful. Each
function corresponds to an agent responsibility in the design doc:

  run_intake            -> Complaint Intake / GenAI Assistant
  gather_evidence       -> Transaction & Device Evidence Agent +
                           Risk Indicator / Customer History Agent
  retrieve_policy_step  -> Banking Policy Retrieval Agent
  reconcile_evidence    -> contradiction/indicator reconciliation
  build_report          -> Reporting & Recommendation Agent
"""
from __future__ import annotations

from typing import Any, Callable, Optional

from ..evidence import tools
from ..evidence.policy_rag import retrieve_policy
from ..genai.intake import extract_complaint_facts
from ..schemas import (
    CaseRecord,
    ComplaintSubmission,
    EvidenceItem,
    EvidenceNotFoundError,
    ExtractedFacts,
    PolicyRetrievalResult,
    Reconciliation,
    ToolUnavailableError,
)
from .report import build_recommendation


def run_intake(case: CaseRecord) -> ExtractedFacts:
    sub = ComplaintSubmission(
        customer_id=case.customer_id,
        transaction_id=case.transaction_id,
        complaint_text=case.complaint_text,
        allegation_type=case.allegation_type,
        case_id=case.case_id,
    )
    return extract_complaint_facts(sub)


def _safe_call(fn: Callable[[str], EvidenceItem],
               key: str,
               missing: list[str]) -> Optional[EvidenceItem]:
    try:
        return fn(key)
    except (EvidenceNotFoundError, ToolUnavailableError) as exc:
        missing.append(f"{fn.__name__}({key}): {exc}")
        return None


def gather_evidence(
    case: CaseRecord,
) -> tuple[list[EvidenceItem], list[str]]:
    """Call every approved read-only tool; collect evidence + gaps."""
    missing: list[str] = []
    calls: list[tuple[Callable[[str], EvidenceItem], str]] = [
        (tools.get_transaction_details, case.transaction_id),
        (tools.get_device_signals, case.transaction_id),
        (tools.get_auth_evidence, case.transaction_id),
        (tools.get_customer_history, case.customer_id),
        (tools.get_location_signals, case.transaction_id),
    ]
    evidence = [
        item
        for fn, key in calls
        if (item := _safe_call(fn, key, missing)) is not None
    ]
    return evidence, missing


def _policy_query(case: CaseRecord, intake: ExtractedFacts) -> str:
    parts = [
        case.allegation_type.value,
        intake.claimed_customer_location or "",
        "card" if "card" in (case.complaint_text.lower()) else "transfer",
        "unauthorized device authentication geo mismatch dispute routing",
    ]
    return " ".join(p for p in parts if p)


def retrieve_policy_step(
    case: CaseRecord, intake: ExtractedFacts
) -> PolicyRetrievalResult:
    return retrieve_policy(_policy_query(case, intake))


def reconcile_evidence(
    evidence: list[EvidenceItem],
    intake: ExtractedFacts,
    missing: list[str],
) -> Reconciliation:
    by_kind = {e.kind: e for e in evidence}
    indicators: list[str] = []
    contradictions: list[str] = []
    mitigating: list[str] = []
    score = 0

    dev = by_kind.get("device")
    if dev and not dev.data.get("recognized"):
        indicators.append("unrecognized_device")
        score += 2
    elif dev:
        mitigating.append("recognized_device")
        score -= 1

    loc = by_kind.get("location")
    if loc and loc.data.get("geo_mismatch"):
        indicators.append("geo_mismatch")
        score += 2
        if intake.claimed_customer_location and (
            intake.claimed_customer_location.lower()
            != loc.data.get("transaction_location", "").lower()
        ):
            contradictions.append(
                f"customer reports being in "
                f"{intake.claimed_customer_location} but transaction is "
                f"associated with {loc.data.get('transaction_location')}"
            )

    auth = by_kind.get("authentication")
    if auth:
        status = auth.data.get("status")
        if status == "unconfirmed":
            indicators.append("authentication_unconfirmed")
            score += 1
            if auth.data.get("otp_issued") and not auth.data.get("otp_verified"):
                indicators.append("otp_issued_not_completed")
        elif status == "confirmed" and (
            auth.data.get("otp_verified")
            or auth.data.get("biometric_verified")
        ):
            mitigating.append("strong_authentication_confirmed")
            score -= 2

    txn = by_kind.get("transaction")
    cust = by_kind.get("customer_history")
    if txn and cust:
        avg = cust.data.get("avg_transaction_amount") or 0
        if avg and txn.data.get("amount", 0) > 3 * avg:
            indicators.append("amount_outlier_vs_history")
            score += 1
        prior = cust.data.get("prior_disputes", [])
        if prior:
            indicators.append(f"prior_disputes:{len(prior)}")
            score += 1
        if txn.data.get("possible_duplicate_of"):
            indicators.append(
                f"possible_duplicate_of:{txn.data['possible_duplicate_of']}"
            )
            score += 1
        if (intake.amount_claimed is not None
                and abs(intake.amount_claimed - txn.data.get("amount", 0)) > 0.01):
            contradictions.append(
                f"claimed amount {intake.amount_claimed} differs from "
                f"transaction amount {txn.data.get('amount')}"
            )

    if intake.input_validation_flags:
        indicators.append("complaint_input_flags_present")
    if intake.unknown_fields:
        missing = missing + [
            f"intake unknown: {u}" for u in intake.unknown_fields
        ]

    return Reconciliation(
        indicators=indicators,
        contradictions=contradictions,
        mitigating_factors=mitigating,
        missing_evidence=missing,
        risk_score=score,
    )


def build_report(
    case: CaseRecord,
    runtime: str,
    intake: ExtractedFacts,
    evidence: list[EvidenceItem],
    policy: PolicyRetrievalResult,
    recon: Reconciliation,
):
    from ..schemas import CaseReport, RuntimeName

    rec = build_recommendation(recon, policy, evidence)
    return CaseReport(
        case_id=case.case_id,
        runtime=RuntimeName(runtime),
        intake=intake,
        evidence=evidence,
        policy=policy,
        reconciliation=recon,
        recommendation=rec,
    )


def run_pipeline(case: CaseRecord, runtime: str):
    """Full evidence pipeline shared by both orchestration runtimes."""
    intake = run_intake(case)
    evidence, missing = gather_evidence(case)
    policy = retrieve_policy_step(case, intake)
    recon = reconcile_evidence(evidence, intake, missing)
    return intake, evidence, policy, recon, build_report(
        case, runtime, intake, evidence, policy, recon
    )
