from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class ApplicationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class Application(BaseModel):
    application_id: UUID
    name: str
    created_at: datetime
    autopilot: bool = False
