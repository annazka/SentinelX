from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field


LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


class TelemetryEvent(BaseModel):
    event_id: UUID
    application_id: UUID
    agent_id: UUID
    timestamp: AwareDatetime
    level: LogLevel
    source: str = Field(min_length=1, max_length=200)
    message: str = Field(max_length=65536)


class TelemetryReceipt(BaseModel):
    event_id: UUID
    accepted: bool = True
    duplicate: bool = False
    incident_id: UUID | None = None
