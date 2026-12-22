"""Google ADK investigation runtime.

ADK comparison implementation behind the same interface as the LangGraph
runtime. The investigation is modelled as a ``SequentialAgent`` of custom
``BaseAgent`` specialists (ADK's sanctioned pattern for deterministic,
tool-calling agents); each writes its structured output into shared
session state, then the pipeline pauses. Disposition is a separate
agent that only runs after the application-level approval gate — the
API layer never invokes it without a recorded analyst decision.
"""
from __future__ import annotations

import asyncio
import json
from typing import Any, AsyncGenerator

from google.adk.agents import BaseAgent, SequentialAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event, EventActions
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from .. import agents
from ..schemas import (
    AnalystReview,
    CaseRecord,
    EvidenceItem,
    ExtractedFacts,
    PolicyRetrievalResult,
    Reconciliation,
)

APP_NAME = "fintrust_adk"
_session_service = InMemorySessionService()


def reset_runtime() -> None:
    """Test hook: drop all ADK sessions."""
    global _session_service
    _session_service = InMemorySessionService()


def _emit(ctx: InvocationContext, text: str,
          state_delta: dict[str, Any] | None = None) -> Event:
    return Event(
        author=ctx.agent.name,
        invocation_id=ctx.invocation_id,
        content=types.Content(
            role="model", parts=[types.Part(text=text)]
        ),
        actions=EventActions(state_delta=state_delta or {}),
    )


def _case(ctx: InvocationContext) -> CaseRecord:
    return CaseRecord(**ctx.session.state["case"])


class IntakeAgent(BaseAgent):
    """Complaint Intake / GenAI Assistant (ADK custom agent)."""

    async def _run_async_impl(
        self, ctx: InvocationContext
    ) -> AsyncGenerator[Event, None]:
        intake = agents.run_intake(_case(ctx))
        yield _emit(
            ctx,
            f"intake complete: category="
            f"{intake.allegation_category.value}, "
            f"unknowns={len(intake.unknown_fields)}, "
            f"flags={len(intake.input_validation_flags)}",
            {"intake": intake.model_dump(mode="json")},
        )


class EvidenceAgent(BaseAgent):
    """Transaction & Device Evidence + Customer History agent."""

    async def _run_async_impl(
        self, ctx: InvocationContext
    ) -> AsyncGenerator[Event, None]:
        evidence, missing = agents.gather_evidence(_case(ctx))
        yield _emit(
            ctx,
            f"evidence gathered: {len(evidence)} items, "
            f"{len(missing)} gaps",
            {"evidence": [e.model_dump(mode="json") for e in evidence],
             "missing_evidence": missing},
        )


class PolicyAgent(BaseAgent):
    """Banking Policy Retrieval agent (citations or abstention)."""

    async def _run_async_impl(
        self, ctx: InvocationContext
    ) -> AsyncGenerator[Event, None]:
        policy = agents.retrieve_policy_step(
            _case(ctx), ExtractedFacts(**ctx.session.state["intake"])
        )
        yield _emit(
            ctx,
            f"policy retrieval: abstained={policy.abstained}, "
            f"citations={len(policy.citations)}",
            {"policy": policy.model_dump(mode="json")},
        )


class ReconcileAgent(BaseAgent):
    """Risk Indicator agent: reconciles signals, no fraud verdict."""

    async def _run_async_impl(
        self, ctx: InvocationContext
    ) -> AsyncGenerator[Event, None]:
        recon = agents.reconcile_evidence(
            [EvidenceItem(**e) for e in ctx.session.state["evidence"]],
            ExtractedFacts(**ctx.session.state["intake"]),
            ctx.session.state.get("missing_evidence", []),
        )
        yield _emit(
            ctx,
            f"reconciled: score={recon.risk_score}, "
            f"indicators={recon.indicators}",
            {"reconciliation": recon.model_dump(mode="json")},
        )


class ReportAgent(BaseAgent):
    """Reporting & Recommendation agent (normalized case report)."""

    async def _run_async_impl(
        self, ctx: InvocationContext
    ) -> AsyncGenerator[Event, None]:
        report = agents.build_report(
            _case(ctx),
            "adk",
            ExtractedFacts(**ctx.session.state["intake"]),
            [EvidenceItem(**e) for e in ctx.session.state["evidence"]],
            PolicyRetrievalResult(**ctx.session.state["policy"]),
            Reconciliation(**ctx.session.state["reconciliation"]),
        )
        yield _emit(
            ctx,
            f"report ready: route="
            f"{report.recommendation.route.value}, "
            f"priority={report.recommendation.priority.value} — "
            f"pausing for human review",
            {"report": report.model_dump(mode="json")},
        )


class DispositionAgent(BaseAgent):
    """Records the analyst disposition. Runs ONLY after the approval
    gate; refuses to execute without a decision in session state."""

    async def _run_async_impl(
        self, ctx: InvocationContext
    ) -> AsyncGenerator[Event, None]:
        decision = ctx.session.state.get("analyst_decision")
        if not decision:
            raise RuntimeError(
                "approval gate: disposition attempted without an analyst "
                "decision in session state"
            )
        review = AnalystReview(**decision)
        recommended = ctx.session.state["report"]["recommendation"]["route"]
        final_route = (
            review.route_override.value
            if review.decision.value == "override_route"
            and review.route_override
            else recommended
            if review.decision.value != "reject_route"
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
        yield _emit(
            ctx,
            f"disposition recorded: {final_route} by {review.analyst_id}",
            {"disposition": disposition},
        )


investigation_pipeline = SequentialAgent(
    name="fintrust_investigation",
    description="Evidence gathering + recommendation pipeline; pauses "
                "for human review before any disposition.",
    sub_agents=[
        IntakeAgent(name="intake_agent"),
        EvidenceAgent(name="evidence_agent"),
        PolicyAgent(name="policy_agent"),
        ReconcileAgent(name="reconcile_agent"),
        ReportAgent(name="report_agent"),
    ],
)

disposition_pipeline = SequentialAgent(
    name="fintrust_disposition",
    description="Analyst decision recording — gated by the application.",
    sub_agents=[DispositionAgent(name="disposition_agent")],
)


async def _run(agent: BaseAgent, session_id: str,
               initial_state: dict[str, Any],
               user_id: str = "system") -> dict[str, Any]:
    session = await _session_service.create_session(
        app_name=APP_NAME,
        user_id=user_id,
        session_id=session_id,
        state=initial_state,
    )
    runner = Runner(
        agent=agent, app_name=APP_NAME, session_service=_session_service
    )
    async for _ in runner.run_async(
        user_id=user_id,
        session_id=session.id,
        new_message=types.Content(
            role="user", parts=[types.Part(text="run investigation")]
        ),
    ):
        pass
    session = await _session_service.get_session(
        app_name=APP_NAME, user_id=user_id, session_id=session.id
    )
    return dict(session.state)


def run_investigation(case: CaseRecord) -> dict[str, Any]:
    """Phase 1: run the ADK pipeline; returns session state containing
    the normalized report (paused before disposition)."""
    return asyncio.run(
        _run(
            investigation_pipeline,
            session_id=f"{case.case_id}-investigate",
            initial_state={"case": json.loads(case.model_dump_json())},
        )
    )


def complete_review(case_id: str,
                    decision: AnalystReview,
                    report_state: dict[str, Any]) -> dict[str, Any]:
    """Phase 2: run the disposition agent in a fresh session seeded with
    the stored report + analyst decision (application-level gate)."""
    return asyncio.run(
        _run(
            disposition_pipeline,
            session_id=f"{case_id}-disposition",
            initial_state={
                "case_id": case_id,
                "report": report_state,
                "analyst_decision": decision.model_dump(mode="json"),
            },
        )
    )
