from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class AgentHeartbeat(BaseModel):
    application_id: UUID
    agent_id: UUID
    timestamp: datetime
    status: Literal["healthy", "degraded", "unhealthy"]


class AgentStatus(BaseModel):
    application_id: UUID
    agent_id: UUID
    status: Literal["healthy", "degraded", "unhealthy", "offline"]
    last_seen_at: datetime | None = None
    revoked_at: datetime | None = None


class AgentRegistration(AgentStatus):
    token: str
