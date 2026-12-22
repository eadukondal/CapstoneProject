"""End-to-end demo: run the reference case BFS-FRD-1001 through BOTH
runtimes (LangGraph and Google ADK), show the normalized reports are
equivalent, then exercise the human-review gate on each.

Usage:  .venv/bin/python scripts/demo.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fintrust import audit, db  # noqa: E402
from fintrust.runtimes import adk_runtime, langgraph_runtime  # noqa: E402
from fintrust.schemas import (  # noqa: E402
    AllegationType,
    AnalystReview,
    CaseReport,
    ReviewDecision,
)

CASE_ID = "BFS-FRD-1001"
COMPLAINT = (
    "I did not make this ₹45,000 online card payment to DigiGadgets. "
    "I was in Bengaluru that evening but the transaction is associated "
    "with Mumbai on an unrecognized device. Authentication was not "
    "completed by me."
)


def fresh_case() -> None:
    db.init_db()
    audit.init_audit()
    if not db.get_case(CASE_ID):
        db.create_case(
            case_id=CASE_ID,
            customer_id="CUST-1024",
            transaction_id="TXN-98765",
            allegation_type=AllegationType.UNAUTHORIZED,
            complaint_text=COMPLAINT,
        )


def normalized(report: CaseReport) -> dict:
    return {
        "route": report.recommendation.route.value,
        "priority": report.recommendation.priority.value,
        "evidence_ids": sorted(report.recommendation.evidence_ids),
        "indicators": sorted(report.reconciliation.indicators),
        "policy_abstained": report.policy.abstained,
        "citations": sorted(
            c.chunk_id for c in report.policy.citations
        ),
    }


def main() -> None:
    fresh_case()
    case = db.get_case(CASE_ID)

    print("=" * 64)
    print("Phase 1 — LangGraph runtime")
    lg_state = langgraph_runtime.run_investigation(case)
    lg_report = CaseReport(**lg_state["report"])
    print(json.dumps(normalized(lg_report), indent=2))

    print("=" * 64)
    print("Phase 1 — Google ADK runtime")
    adk_state = adk_runtime.run_investigation(case)
    adk_report = CaseReport(**adk_state["report"])
    print(json.dumps(normalized(adk_report), indent=2))

    print("=" * 64)
    same = normalized(lg_report) == normalized(adk_report)
    print(f"PARITY CHECK: {'PASS' if same else 'FAIL'} "
          f"(normalized reports identical: {same})")

    for ev in lg_report.evidence:
        audit.log_event(CASE_ID, "evidence_retrieved", "system",
                        {"evidence_id": ev.evidence_id,
                         "source_tool": ev.source_tool})
    audit.log_event(CASE_ID, "recommendation_generated", "system",
                    {"route": lg_report.recommendation.route.value,
                     "priority": lg_report.recommendation.priority.value})

    review = AnalystReview(
        analyst_id="ANALYST-MEERA",
        decision=ReviewDecision.APPROVE_ROUTE,
        rationale="Evidence supports escalation: unrecognized device, "
                  "geo-mismatch and unconfirmed authentication.",
    )
    print("=" * 64)
    print("Phase 2 — human review gate (both runtimes)")
    lg_final = langgraph_runtime.complete_review(CASE_ID, review)
    print("langgraph disposition:", lg_final["disposition"])
    adk_final = adk_runtime.complete_review(
        CASE_ID, review, report_state=adk_report.model_dump(mode="json")
    )
    print("adk disposition:", adk_final["disposition"])
    audit.log_event(CASE_ID, "analyst_decision", "ANALYST-MEERA",
                    {"decision": review.decision.value,
                     "final_route": str(lg_final["disposition"]
                                        ["final_route"])})

    print("=" * 64)
    print("Audit chain:", audit.verify_chain())


if __name__ == "__main__":
    main()
