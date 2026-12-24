from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class ApplicationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class AutopilotSetting(BaseModel):
    enabled: bool
    actions: list[Literal["enable_fail_closed", "enter_database_limited_mode", "open_circuit_breaker",
                          "apply_resource_limits", "enable_safe_error_handler", "rollback_failed_transaction",
                          "enforce_idempotency_guard", "enable_exception_validation"]] = Field(default_factory=list, max_length=8)


class Application(BaseModel):
    application_id: UUID
    name: str
    created_at: datetime
    autopilot: bool = False
