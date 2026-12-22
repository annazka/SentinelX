from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field, JsonValue

from app.schemas.action import ActionRecord, ApprovalRecord
from app.schemas.analysis import AnalysisRun
from app.schemas.incident import Incident
from app.schemas.telemetry import TelemetryEvent
from app.schemas.verification import VerificationRecord


class EvidenceLog(TelemetryEvent):
    received_at: AwareDatetime


class TimelineEvent(BaseModel):
    audit_id: UUID | None = None
    timestamp: AwareDatetime
    event_type: str
    actor_type: Literal["user", "agent", "system"]
    actor_id: UUID | None = None
    details: dict[str, JsonValue] = Field(default_factory=dict)


class IncidentMetrics(BaseModel):
    detection_seconds: float | None = None
    recovery_seconds: float | None = None
    evidence_count: int
    included_evidence_count: int


class IncidentReport(BaseModel):
    incident: Incident
    metrics: IncidentMetrics
    evidence: list[EvidenceLog]
    analysis_runs: list[AnalysisRun]
    actions: list[ActionRecord]
    approvals: list[ApprovalRecord]
    verification_results: list[VerificationRecord]
    timeline: list[TimelineEvent]
