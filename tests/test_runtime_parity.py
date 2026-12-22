"""Cross-runtime parity: LangGraph and ADK must produce equivalent
normalized recommendations on identical inputs."""
from fintrust import db
from fintrust.runtimes import adk_runtime, langgraph_runtime
from fintrust.schemas import (
    AllegationType,
    AnalystReview,
    CaseReport,
    ReviewDecision,
)


def _case(case_id="BFS-FRD-1001", txn="TXN-98765",
          customer="CUST-1024", alleg=AllegationType.UNAUTHORIZED,
          text=None):
    if not db.get_case(case_id):
        db.create_case(
            case_id=case_id,
            customer_id=customer,
            transaction_id=txn,
            allegation_type=alleg,
            complaint_text=text or (
                "I did not make this ₹45,000 online card payment to "
                "DigiGadgets. I was in Bengaluru that evening but the "
                "transaction is associated with Mumbai on an "
                "unrecognized device. Authentication was not completed."
            ),
        )
    return db.get_case(case_id)


def _normalized(report: CaseReport) -> dict:
    return {
        "route": report.recommendation.route.value,
        "priority": report.recommendation.priority.value,
        "evidence_ids": sorted(report.recommendation.evidence_ids),
        "indicators": sorted(report.reconciliation.indicators),
        "contradictions": sorted(report.reconciliation.contradictions),
        "policy_abstained": report.policy.abstained,
        "citations": sorted(c.chunk_id for c in report.policy.citations),
        "requires_human": report.recommendation.requires_human_decision,
    }


def test_langgraph_pauses_before_review():
    state = langgraph_runtime.run_investigation(_case())
    assert "report" in state
    assert "disposition" not in state
    assert state["trace"][-1] == "report"


def test_adk_pauses_before_review():
    state = adk_runtime.run_investigation(_case())
    assert "report" in state
    assert "disposition" not in state


def test_runtimes_produce_equivalent_reports():
    case = _case()
    lg = CaseReport(**langgraph_runtime.run_investigation(case)["report"])
    adk = CaseReport(**adk_runtime.run_investigation(case)["report"])
    assert _normalized(lg) == _normalized(adk)


def test_reference_case_escalates_to_fraud_team():
    case = _case()
    lg = CaseReport(**langgraph_runtime.run_investigation(case)["report"])
    assert lg.recommendation.route.value == "ESCALATE_FRAUD_TEAM"
    assert lg.recommendation.priority.value == "P1"
    assert lg.recommendation.requires_human_decision is True
    assert "unrecognized_device" in lg.reconciliation.indicators
    assert "geo_mismatch" in lg.reconciliation.indicators


def test_human_review_gate_records_disposition():
    case = _case()
    langgraph_runtime.run_investigation(case)
    review = AnalystReview(
        analyst_id="ANALYST-MEERA",
        decision=ReviewDecision.APPROVE_ROUTE,
        rationale="Evidence supports escalation to the fraud team.",
    )
    final = langgraph_runtime.complete_review(case.case_id, review)
    disp = final["disposition"]
    assert disp["final_route"] == disp["recommended_route"]
    assert disp["decided_by"] == "ANALYST-MEERA"

    adk = CaseReport(**adk_runtime.run_investigation(case)["report"])
    adk_final = adk_runtime.complete_review(
        case.case_id, review, report_state=adk.model_dump()
    )
    assert adk_final["disposition"]["final_route"] == disp["final_route"]


def test_low_risk_duplicate_case_routes_lower():
    case = _case(
        case_id="BFS-FRD-2002", txn="TXN-55002", customer="CUST-2048",
        alleg=AllegationType.DUPLICATE,
        text="I was charged twice ₹1,200 at CityFuel Station in Pune — "
             "duplicate debit a few minutes apart on my own card.",
    )
    lg = CaseReport(**langgraph_runtime.run_investigation(case)["report"])
    assert lg.recommendation.route.value != "ESCALATE_FRAUD_TEAM"
    assert lg.recommendation.priority.value in ("P2", "P3")


def test_missing_evidence_forces_manual_review():
    from fintrust.evidence import store

    store.simulate_outage("devices", True)
    store.simulate_outage("auth_sessions", True)
    case = _case()
    lg = CaseReport(**langgraph_runtime.run_investigation(case)["report"])
    assert (
        lg.recommendation.route.value
        == "INSUFFICIENT_EVIDENCE_MANUAL_REVIEW"
    )
    assert lg.reconciliation.missing_evidence
