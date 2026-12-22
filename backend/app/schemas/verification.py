from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field


class VerificationCheck(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    category: Literal["functionality", "security"]
    passed: bool
    evidence: str = Field(min_length=1, max_length=1000)


class VerificationResult(BaseModel):
    action_id: UUID
    passed: bool
    checks: list[VerificationCheck] = Field(min_length=1, max_length=20)
    timestamp: AwareDatetime


class VerificationRecord(VerificationResult):
    verification_id: UUID
