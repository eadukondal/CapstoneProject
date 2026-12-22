"""FinTrust case-management REST API.

Validates intake, authenticates/authorizes callers, persists cases,
runs either investigation runtime, enforces the human-review gate and
exposes the audit trail. No endpoint performs refunds, freezes or final
fraud decisions — the only consequential action is an analyst's
recorded routing disposition.
"""
from __future__ import annotations

from typing import Any, Optional

from fastapi import Depends, FastAPI, HTTPException, Security, status
from fastapi.security import APIKeyHeader
from pydantic import BaseModel

from .. import audit, config, db
from ..evidence import store
from ..runtimes import adk_runtime, langgraph_runtime
from ..schemas import (
    AllegationType,
    AnalystReview,
    AuditEvent,
    CaseRecord,
    CaseReport,
    CaseStatus,
    ComplaintSubmission,
    EvidenceNotFoundError,
    ReviewDecision,
    ReviewRequest,
    RuntimeName,
    ToolUnavailableError,
    utcnow,
)

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


class User(BaseModel):
    user_id: str
    role: str


def current_user(key: Optional[str] = Security(api_key_header)) -> User:
    if not key or key not in config.API_KEYS:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="missing or invalid API key",
        )
    info = config.API_KEYS[key]
    return User(user_id=info["user_id"], role=info["role"])


def require_role(*roles: str):
    def dep(user: User = Depends(current_user)) -> User:
        if user.role not in roles and user.role != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"role '{user.role}' lacks permission "
                       f"(requires one of {roles})",
            )
        return user
    return dep


def _get_or_404(case_id: str) -> CaseRecord:
    case = db.get_case(case_id)
    if case is None:
        raise HTTPException(404, f"case {case_id} not found")
    return case


def _assert_case_access(case: CaseRecord, user: User) -> None:
    if user.role in ("analyst", "admin"):
        return
    if case.customer_id != user.user_id:
        raise HTTPException(403, "customers may only access their own cases")


def create_app() -> FastAPI:
    app = FastAPI(
        title="FinTrust Fraud Investigation API",
        version="0.1.0",
        description="Explainable, human-governed dispute investigation.",
    )
    db.init_db()
    audit.init_audit()

    # ---------------------------------------------------------- health
    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "fintrust"}

    # ---------------------------------------------------------- intake
    @app.post("/cases", response_model=CaseRecord,
              status_code=status.HTTP_201_CREATED)
    def create_case(sub: ComplaintSubmission,
                    user: User = Depends(require_role("customer"))) -> CaseRecord:
        if sub.customer_id != user.user_id and user.role != "admin":
            raise HTTPException(
                403, "customers may only file cases for themselves"
            )
        # Ownership check: the referenced transaction must belong to the
        # customer on the case, otherwise investigation evidence would
        # expose another customer's records. Unknown transactions are
        # allowed — they surface as missing_evidence during
        # investigation rather than leaking data.
        try:
            txn = store.get("transactions", sub.transaction_id)
        except ToolUnavailableError:
            raise HTTPException(
                503, "transaction evidence store unavailable; "
                     "cannot verify transaction ownership"
            )
        except EvidenceNotFoundError:
            txn = None
        if txn is not None and txn.get("customer_id") != sub.customer_id:
            raise HTTPException(
                403, "transaction does not belong to this customer"
            )
        case_id = sub.case_id or db.next_case_id()
        if db.get_case(case_id):
            raise HTTPException(409, f"case {case_id} already exists")
        case = db.create_case(
            case_id=case_id,
            customer_id=sub.customer_id,
            transaction_id=sub.transaction_id,
            allegation_type=AllegationType(sub.allegation_type),
            complaint_text=sub.complaint_text,
        )
        audit.log_event(
            case.case_id, "case_created", user.user_id,
            {"customer_id": case.customer_id,
             "transaction_id": case.transaction_id,
             "allegation_type": case.allegation_type.value},
        )
        return case

    @app.get("/cases", response_model=list[CaseRecord])
    def list_cases(user: User = Depends(current_user)) -> list[CaseRecord]:
        if user.role in ("analyst", "admin"):
            return db.list_cases()
        return db.list_cases(customer_id=user.user_id)

    @app.get("/cases/{case_id}", response_model=CaseRecord)
    def get_case(case_id: str,
                 user: User = Depends(current_user)) -> CaseRecord:
        case = _get_or_404(case_id)
        _assert_case_access(case, user)
        return case

    # -------------------------------------------------- investigation
    @app.post("/cases/{case_id}/investigate",
              response_model=CaseReport)
    def investigate(
        case_id: str,
        runtime: RuntimeName = RuntimeName.LANGGRAPH,
        user: User = Depends(require_role("analyst")),
    ) -> CaseReport:
        case = _get_or_404(case_id)
        if case.status not in (
            CaseStatus.CREATED, CaseStatus.INTAKE_COMPLETE,
        ):
            raise HTTPException(
                409, f"case {case_id} is {case.status}; "
                     f"cannot re-run investigation"
            )
        db.update_case(case_id, status=CaseStatus.INVESTIGATING,
                       runtime=runtime)
        audit.log_event(case_id, "investigation_started",
                        user.user_id, {"runtime": runtime.value})

        try:
            if runtime == RuntimeName.LANGGRAPH:
                state = langgraph_runtime.run_investigation(case)
            else:
                state = adk_runtime.run_investigation(case)
        except HTTPException:
            raise
        except Exception as exc:
            # Revert to CREATED so a transient runtime failure does not
            # permanently strand the case in INVESTIGATING.
            db.update_case(case_id, status=CaseStatus.CREATED)
            audit.log_event(
                case_id, "investigation_failed", "system",
                {"runtime": runtime.value, "error": str(exc)[:500]},
            )
            raise HTTPException(
                502, f"investigation runtime failed: {exc}"
            ) from exc

        report = CaseReport(**state["report"])
        for ev in report.evidence:
            audit.log_event(case_id, "evidence_retrieved", "system",
                            {"evidence_id": ev.evidence_id,
                             "source_tool": ev.source_tool,
                             "summary": ev.summary})
        audit.log_event(
            case_id, "recommendation_generated", "system",
            {"runtime": runtime.value,
             "route": report.recommendation.route.value,
             "priority": report.recommendation.priority.value,
             "policy_abstained": report.policy.abstained,
             "citations": [c.chunk_id
                           for c in report.policy.citations]},
        )
        db.update_case(
            case_id,
            status=CaseStatus.PENDING_REVIEW,
            intake=report.intake,
            report=report,
            runtime=runtime,
        )
        return report

    @app.get("/cases/{case_id}/report", response_model=CaseReport)
    def get_report(case_id: str,
                   user: User = Depends(current_user)) -> CaseReport:
        case = _get_or_404(case_id)
        _assert_case_access(case, user)
        if not case.report:
            raise HTTPException(404, "no report yet — run investigation")
        return case.report

    @app.get("/review-queue", response_model=list[CaseRecord])
    def review_queue(
        user: User = Depends(require_role("analyst")),
    ) -> list[CaseRecord]:
        return [c for c in db.list_cases()
                if c.status == CaseStatus.PENDING_REVIEW]

    # ------------------------------------------------------ human gate
    @app.post("/cases/{case_id}/review", response_model=CaseRecord)
    def review(case_id: str,
               req: ReviewRequest,
               user: User = Depends(require_role("analyst"))) -> CaseRecord:
        case = _get_or_404(case_id)
        if case.status != CaseStatus.PENDING_REVIEW:
            raise HTTPException(
                409,
                "human review gate: case must be PENDING_REVIEW "
                f"(currently {case.status})",
            )
        if req.decision == ReviewDecision.OVERRIDE_ROUTE \
                and req.route_override is None:
            raise HTTPException(
                422, "route_override is required for override_route"
            )
        review = AnalystReview(
            analyst_id=user.user_id,
            decision=req.decision,
            rationale=req.rationale,
            route_override=req.route_override,
        )
        if case.runtime == RuntimeName.LANGGRAPH:
            state = langgraph_runtime.complete_review(case_id, review)
        else:
            state = adk_runtime.complete_review(
                case_id, review,
                report_state=case.report.model_dump(mode="json")
                if case.report else {},
            )
        disposition = state.get("disposition") or {}
        if not disposition:
            raise HTTPException(
                502, "runtime completed review without a disposition"
            )
        audit.log_event(
            case_id, "analyst_decision", user.user_id,
            {"decision": req.decision.value,
             "rationale": req.rationale,
             "recommended_route": disposition.get("recommended_route"),
             "final_route": disposition.get("final_route")},
        )
        return db.update_case(
            case_id, status=CaseStatus.REVIEW_COMPLETE, review=review
        )

    # ---------------------------------------------------------- audit
    @app.get("/cases/{case_id}/audit",
             response_model=list[AuditEvent])
    def case_audit(case_id: str,
                   user: User = Depends(require_role("analyst"))
                   ) -> list[AuditEvent]:
        _get_or_404(case_id)
        return audit.get_events(case_id)

    @app.get("/audit/verify")
    def verify_audit(user: User = Depends(require_role("admin", "analyst"))
                     ) -> dict[str, Any]:
        return audit.verify_chain()

    return app


app = create_app()
