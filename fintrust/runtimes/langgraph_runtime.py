"""LangGraph investigation runtime.

Explicit state graph with a checkpointer and a hard interrupt before the
human-review node — the graph cannot reach a disposition without an
analyst decision being written back into state.

Phase 1 (``run_investigation``): intake -> evidence -> policy ->
reconcile -> report, then the graph pauses at the ``human_review``
interrupt.

Phase 2 (``complete_review``): the API layer writes the analyst decision
into checkpointed state and resumes; the ``human_review`` node records
the disposition.
"""
from __future__ import annotations

import json
from typing import Any, TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from .. import agents
from ..schemas import AnalystReview, CaseRecord, utcnow


class InvestigationState(TypedDict, total=False):
    case: dict[str, Any]
    intake: dict[str, Any]
    evidence: list[dict[str, Any]]
    policy: dict[str, Any]
    reconciliation: dict[str, Any]
    report: dict[str, Any]
    missing_evidence: list[str]
    analyst_decision: dict[str, Any]
    disposition: dict[str, Any]
    trace: list[str]


def _trace(state: InvestigationState, node: str) -> dict[str, list[str]]:
    return {"trace": state.get("trace", []) + [node]}


def _case(state: InvestigationState) -> CaseRecord:
    return CaseRecord(**state["case"])


def intake_node(state: InvestigationState) -> dict[str, Any]:
    intake = agents.run_intake(_case(state))
    return {**_trace(state, "intake"), "intake": intake.model_dump(mode="json")}


def evidence_node(state: InvestigationState) -> dict[str, Any]:
    evidence, missing = agents.gather_evidence(_case(state))
    return {
        **_trace(state, "evidence"),
        "evidence": [e.model_dump(mode="json") for e in evidence],
        "missing_evidence": missing,
    }


def policy_node(state: InvestigationState) -> dict[str, Any]:
    from ..schemas import ExtractedFacts

    policy = agents.retrieve_policy_step(
        _case(state), ExtractedFacts(**state["intake"])
    )
    return {**_trace(state, "policy_retrieval"),
            "policy": policy.model_dump(mode="json")}


def reconcile_node(state: InvestigationState) -> dict[str, Any]:
    from ..schemas import EvidenceItem, ExtractedFacts

    recon = agents.reconcile_evidence(
        [EvidenceItem(**e) for e in state["evidence"]],
        ExtractedFacts(**state["intake"]),
        state.get("missing_evidence", []),
    )
    return {**_trace(state, "reconcile"),
            "reconciliation": recon.model_dump(mode="json")}


def report_node(state: InvestigationState) -> dict[str, Any]:
    from ..schemas import (
        EvidenceItem,
        ExtractedFacts,
        PolicyRetrievalResult,
        Reconciliation,
    )

    report = agents.build_report(
        _case(state),
        "langgraph",
        ExtractedFacts(**state["intake"]),
        [EvidenceItem(**e) for e in state["evidence"]],
        PolicyRetrievalResult(**state["policy"]),
        Reconciliation(**state["reconciliation"]),
    )
    return {**_trace(state, "report"), "report": report.model_dump(mode="json")}


def human_review_node(state: InvestigationState) -> dict[str, Any]:
    """Enforced decision gate: refuses to produce a disposition without a
    valid analyst decision in state."""
    decision = state.get("analyst_decision")
    if not decision:
        raise RuntimeError(
            "human review gate reached without analyst decision — refusing "
            "to produce a disposition"
        )
    review = AnalystReview(**decision)
    report = state["report"]
    recommended = report["recommendation"]["route"]
    final_route = (
        review.route_override.value
        if review.decision.value == "override_route" and review.route_override
        else recommended if review.decision.value != "reject_route"
        else "RETURNED_FOR_REINVESTIGATION"
    )
    disposition = {
        "recommended_route": recommended,
        "final_route": final_route,
        "decision": review.decision.value,
        "decided_by": review.analyst_id,
        "decided_at": review.reviewed_at,
        "note": "analyst disposition recorded; no automated refund, "
                "freeze or fraud verdict performed",
    }
    return {**_trace(state, "human_review"), "disposition": disposition}


_checkpointer = MemorySaver()


def _build_graph():
    g = StateGraph(InvestigationState)
    g.add_node("intake", intake_node)
    g.add_node("evidence", evidence_node)
    g.add_node("policy_retrieval", policy_node)
    g.add_node("reconcile", reconcile_node)
    g.add_node("report", report_node)
    g.add_node("human_review", human_review_node)
    g.add_edge(START, "intake")
    g.add_edge("intake", "evidence")
    g.add_edge("evidence", "policy_retrieval")
    g.add_edge("policy_retrieval", "reconcile")
    g.add_edge("reconcile", "report")
    g.add_edge("report", "human_review")
    g.add_edge("human_review", END)
    return g.compile(
        checkpointer=_checkpointer,
        interrupt_before=["human_review"],
    )


_graph = _build_graph()


def reset_runtime() -> None:
    """Test hook: drop all checkpointed threads and rebuild the graph."""
    global _checkpointer, _graph
    _checkpointer = MemorySaver()
    _graph = _build_graph()


def _config(case_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": case_id}}


def run_investigation(case: CaseRecord) -> dict[str, Any]:
    """Phase 1: run to the human-review interrupt; return checkpointed
    state (contains the report, paused before disposition)."""
    initial: InvestigationState = {
        "case": json.loads(case.model_dump_json()),
        "trace": [],
    }
    state = _graph.invoke(initial, config=_config(case.case_id))
    return state


def get_state(case_id: str) -> dict[str, Any]:
    snap = _graph.get_state(_config(case_id))
    return dict(snap.values) if snap else {}


def complete_review(case_id: str,
                    decision: AnalystReview) -> dict[str, Any]:
    """Phase 2: write analyst decision into state and resume the graph."""
    cfg = _config(case_id)
    _graph.update_state(
        cfg, {"analyst_decision": decision.model_dump(mode="json")},
        as_node="report",
    )
    return _graph.invoke(None, config=cfg)
