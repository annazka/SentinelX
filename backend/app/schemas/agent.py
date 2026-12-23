from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, computed_field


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

    @computed_field
    @property
    def connection_status(self) -> Literal["online", "offline"]:
        if (self.revoked_at is not None or self.status == "offline" or self.last_seen_at is None
                or self.last_seen_at.tzinfo is None):
            return "offline"
        return "online" if self.last_seen_at >= datetime.now(timezone.utc) - timedelta(seconds=120) else "offline"


class AgentRegistration(AgentStatus):
    token: str
