"""Normalized recommendation engine.

Translates reconciliation signals + policy retrieval into a review route
and priority. It deliberately never emits a fraud verdict — only where
the case should go next — and always sets ``requires_human_decision``.
"""
from __future__ import annotations

from ..schemas import (
    EvidenceItem,
    PolicyRetrievalResult,
    Priority,
    Recommendation,
    Reconciliation,
    ReviewRoute,
)


def build_recommendation(
    recon: Reconciliation,
    policy: PolicyRetrievalResult,
    evidence: list[EvidenceItem],
) -> Recommendation:
    missing = list(recon.missing_evidence)
    if policy.abstained:
        missing.append(f"policy retrieval abstained: {policy.reason}")

    hard_missing = any(
        not m.startswith("intake unknown:") for m in missing
    )

    if hard_missing:
        route, prio = (
            ReviewRoute.INSUFFICIENT_EVIDENCE_MANUAL_REVIEW,
            Priority.P2,
        )
        rationale = (
            f"{len(missing)} evidence/policy gaps prevent reliable "
            f"routing; per policy, missing evidence forces manual review. "
            f"Observed score={recon.risk_score}."
        )
    elif recon.risk_score >= 4:
        route, prio = ReviewRoute.ESCALATE_FRAUD_TEAM, Priority.P1
        rationale = (
            f"risk score {recon.risk_score} >= 4 with indicators "
            f"{recon.indicators}; policy routes elevated-risk disputes "
            f"to the fraud team at P1."
        )
    elif recon.risk_score >= 2 or recon.contradictions:
        route, prio = ReviewRoute.ENHANCED_MANUAL_REVIEW, Priority.P1
        rationale = (
            f"partial indicators/contradictions "
            f"(score={recon.risk_score}, "
            f"contradictions={len(recon.contradictions)}) require "
            f"enhanced manual review."
        )
    elif "strong_authentication_confirmed" in recon.mitigating_factors:
        route, prio = (
            ReviewRoute.CUSTOMER_CONFIRMATION_REQUIRED,
            Priority.P2,
        )
        rationale = (
            "strong authentication confirmed on file; policy routes "
            "such disputes to customer reconfirmation before any "
            "consequential action."
        )
    else:
        route, prio = ReviewRoute.STANDARD_DISPUTE_REVIEW, Priority.P3
        rationale = (
            f"low-signal dispute (score={recon.risk_score}); standard "
            f"dispute review queue applies pending analyst approval."
        )

    return Recommendation(
        route=route,
        priority=prio,
        rationale=rationale,
        evidence_ids=[e.evidence_id for e in evidence],
        policy_citations=policy.citations,
        missing_evidence=missing,
        requires_human_decision=True,
    )
