"""Pydantic schemas shared across API, tools, agents and runtimes."""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------- enums

class AllegationType(str, Enum):
    UNAUTHORIZED = "unauthorized"
    DUPLICATE = "duplicate"
    SUSPICIOUS = "suspicious"


class CaseStatus(str, Enum):
    CREATED = "CREATED"
    INTAKE_COMPLETE = "INTAKE_COMPLETE"
    INVESTIGATING = "INVESTIGATING"
    PENDING_REVIEW = "PENDING_REVIEW"
    REVIEW_COMPLETE = "REVIEW_COMPLETE"


class ReviewRoute(str, Enum):
    """Where the case should go next. Never a final fraud verdict."""

    ESCALATE_FRAUD_TEAM = "ESCALATE_FRAUD_TEAM"
    ENHANCED_MANUAL_REVIEW = "ENHANCED_MANUAL_REVIEW"
    CUSTOMER_CONFIRMATION_REQUIRED = "CUSTOMER_CONFIRMATION_REQUIRED"
    STANDARD_DISPUTE_REVIEW = "STANDARD_DISPUTE_REVIEW"
    INSUFFICIENT_EVIDENCE_MANUAL_REVIEW = "INSUFFICIENT_EVIDENCE_MANUAL_REVIEW"


class Priority(str, Enum):
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"


class RuntimeName(str, Enum):
    LANGGRAPH = "langgraph"
    ADK = "adk"


class ReviewDecision(str, Enum):
    APPROVE_ROUTE = "approve_route"
    REJECT_ROUTE = "reject_route"
    OVERRIDE_ROUTE = "override_route"


# ---------------------------------------------------------------- models

class ComplaintSubmission(BaseModel):
    customer_id: str = Field(..., min_length=3, max_length=64)
    transaction_id: str = Field(..., min_length=3, max_length=64)
    complaint_text: str = Field(..., min_length=10, max_length=4000)
    allegation_type: AllegationType
    case_id: Optional[str] = Field(default=None, max_length=64)


class ExtractedFacts(BaseModel):
    allegation_category: AllegationType
    summary: str
    amount_claimed: Optional[float] = None
    currency: Optional[str] = None
    merchant_or_beneficiary: Optional[str] = None
    claimed_customer_location: Optional[str] = None
    claimed_transaction_location: Optional[str] = None
    device_claim: Optional[str] = None
    structured_facts: dict[str, Any] = Field(default_factory=dict)
    unknown_fields: list[str] = Field(default_factory=list)
    input_validation_flags: list[str] = Field(default_factory=list)


class EvidenceItem(BaseModel):
    evidence_id: str
    source_tool: str
    kind: str
    summary: str
    data: dict[str, Any] = Field(default_factory=dict)


class PolicyCitation(BaseModel):
    document: str
    version: str
    section: str
    chunk_id: str
    excerpt: str
    score: float


class PolicyRetrievalResult(BaseModel):
    abstained: bool
    reason: Optional[str] = None
    citations: list[PolicyCitation] = Field(default_factory=list)


class Reconciliation(BaseModel):
    indicators: list[str] = Field(default_factory=list)
    contradictions: list[str] = Field(default_factory=list)
    mitigating_factors: list[str] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)
    risk_score: int = 0


class Recommendation(BaseModel):
    route: ReviewRoute
    priority: Priority
    rationale: str
    evidence_ids: list[str] = Field(default_factory=list)
    policy_citations: list[PolicyCitation] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)
    requires_human_decision: bool = True
    disclaimer: str = (
        "Routing recommendation only. No refund, freeze or final fraud "
        "determination is made by the system."
    )


class CaseReport(BaseModel):
    case_id: str
    runtime: RuntimeName
    intake: ExtractedFacts
    evidence: list[EvidenceItem] = Field(default_factory=list)
    policy: PolicyRetrievalResult
    reconciliation: Reconciliation
    recommendation: Recommendation
    generated_at: str = Field(default_factory=utcnow)


class AnalystReview(BaseModel):
    analyst_id: str
    decision: ReviewDecision
    rationale: str = Field(..., min_length=10, max_length=2000)
    route_override: Optional[ReviewRoute] = None
    reviewed_at: str = Field(default_factory=utcnow)


class ReviewRequest(BaseModel):
    decision: ReviewDecision
    rationale: str = Field(..., min_length=10, max_length=2000)
    route_override: Optional[ReviewRoute] = None


class AuditEvent(BaseModel):
    seq: int
    case_id: str
    event_type: str
    actor: str
    payload: dict[str, Any]
    prev_hash: str
    event_hash: str
    created_at: str


class CaseRecord(BaseModel):
    case_id: str
    customer_id: str
    transaction_id: str
    allegation_type: AllegationType
    complaint_text: str
    status: CaseStatus
    intake: Optional[ExtractedFacts] = None
    report: Optional[CaseReport] = None
    review: Optional[AnalystReview] = None
    runtime: Optional[RuntimeName] = None
    created_at: str
    updated_at: str


# ---------------------------------------------------------------- errors

class ToolUnavailableError(RuntimeError):
    """An approved evidence service is unreachable / out of scope."""


class EvidenceNotFoundError(RuntimeError):
    """Requested evidence does not exist in the synthetic store."""
