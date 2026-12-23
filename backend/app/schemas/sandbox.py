from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.schemas.incident import IncidentScenario


class SandboxTrigger(BaseModel):
    scenario: IncidentScenario


class SandboxReset(BaseModel):
    scenario: IncidentScenario | None = None


class SandboxScenarioState(BaseModel):
    failing: bool
    mitigated: bool


class SandboxStatus(BaseModel):
    application_id: UUID
    scenarios: dict[IncidentScenario, SandboxScenarioState]


class SandboxTriggerResult(BaseModel):
    application_id: UUID
    scenario: IncidentScenario
    status: Literal["triggered"]


class SandboxResetResult(BaseModel):
    application_id: UUID
    reset: list[IncidentScenario]
