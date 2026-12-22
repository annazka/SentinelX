from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field, JsonValue

from app.schemas.incident import RiskLevel


class MitigationPlan(BaseModel):
    incident_id: UUID
    action_type: str = Field(min_length=1)
    parameters: dict[str, JsonValue] = Field(default_factory=dict)
    risk: RiskLevel
    requires_approval: bool


class MitigationAction(MitigationPlan):
    action_id: UUID
    application_id: UUID
    agent_id: UUID


class ActionRecord(MitigationAction):
    status: Literal[
        "proposed", "awaiting_approval", "approved", "rejected", "executing",
        "succeeded", "failed", "timed_out",
    ]
    run_id: UUID | None = None
    policy_reason: str | None = None
    evidence: list[str] = Field(default_factory=list)
    created_at: datetime
    completed_at: datetime | None = None
    dispatched_at: datetime | None = None
    execution_deadline_at: datetime | None = None


class ApprovalReason(BaseModel):
    reason: str | None = Field(default=None, max_length=1000)


class ApprovalDecision(BaseModel):
    decision: Literal["approved", "rejected"]
    reason: str | None = None


class ApprovalRecord(ApprovalDecision):
    approval_id: UUID
    action_id: UUID
    approver_id: UUID
    timestamp: datetime


class ActionResult(BaseModel):
    action_id: UUID
    status: Literal["succeeded", "failed", "rejected", "timed_out"]
    evidence: list[Annotated[str, Field(min_length=1, max_length=1000)]] = Field(min_length=1, max_length=20)
    timestamp: AwareDatetime


class ActionClaim(BaseModel):
    application_id: UUID
    agent_id: UUID


class ActionDispatch(BaseModel):
    action: ActionRecord | None = None
