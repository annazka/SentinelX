from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.action import MitigationPlan
from app.schemas.incident import RiskLevel


RecommendedAction = Literal[
    "enable_fail_closed",
    "enter_database_limited_mode",
    "open_circuit_breaker",
    "apply_resource_limits",
    "enable_safe_error_handler",
    "rollback_failed_transaction",
    "enforce_idempotency_guard",
    "enable_exception_validation",
    "escalate",
]


class GeminiFindings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    suspected_cause: str = Field(min_length=1, max_length=1000)
    risk: RiskLevel
    confidence: float = Field(ge=0, le=1)
    evidence_indices: list[int] = Field(min_length=1, max_length=20)
    recommended_action: RecommendedAction
    rationale: str = Field(min_length=1, max_length=1000)


class IncidentAnalysis(BaseModel):
    incident_id: UUID
    model: str
    suspected_cause: str
    risk: RiskLevel
    confidence: float
    evidence_event_ids: list[UUID]
    rationale: str
    plan: MitigationPlan | None = None


class AnalysisRun(BaseModel):
    run_id: UUID
    incident_id: UUID
    status: Literal["running", "succeeded", "failed"]
    analysis: IncidentAnalysis | None = None
    started_at: datetime
    finished_at: datetime | None = None
