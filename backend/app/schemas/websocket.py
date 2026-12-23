from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field, JsonValue


class WebSocketMessage(BaseModel):
    type: str = Field(min_length=1, max_length=80)
    message_id: UUID
    sent_at: AwareDatetime
    data: dict[str, JsonValue]


class AgentIdentity(BaseModel):
    application_id: UUID
    agent_id: UUID


class AgentHello(AgentIdentity):
    agent_version: str = Field(min_length=1, max_length=100)
