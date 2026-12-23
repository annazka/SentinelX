from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


RiskLevel = Literal["low", "medium", "high", "critical"]
IncidentStatus = Literal[
    "detected",
    "investigating",
    "awaiting_approval",
    "mitigating",
    "verifying",
    "resolved",
    "escalated",
]
IncidentScenario = Literal[
    "authentication_failure",
    "database_failure",
    "external_api_failure",
    "resource_exhaustion",
    "sensitive_error_exposure",
    "transaction_corruption",
    "race_condition",
    "unhandled_exception",
]


class Incident(BaseModel):
    incident_id: UUID
    application_id: UUID
    agent_id: UUID
    scenario: IncidentScenario
    status: IncidentStatus
    detected_at: datetime
    risk: RiskLevel | None = None
    suspected_cause: str | None = None
    evidence_event_ids: list[UUID] = Field(default_factory=list)
    resolved_at: datetime | None = None
