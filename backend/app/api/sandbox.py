import os
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ValidationError

from app.api.agents import require_owned_application
from app.auth import get_current_user_id
from app.schemas.sandbox import (
    SandboxReset, SandboxResetResult, SandboxStatus, SandboxTrigger, SandboxTriggerResult,
)


router = APIRouter(prefix="/api/v1/applications/{application_id}/sandbox", tags=["Sandbox"])


def sandbox_request(
    application_id: UUID, owner_id: UUID, method: str, operation: str,
    response_model: type[BaseModel], payload: dict | None = None,
):
    require_owned_application(application_id, owner_id)

    url = os.environ.get("SENTINELX_SANDBOX_CONTROL_URL", "").strip().rstrip("/")
    token = os.environ.get("SENTINELX_SANDBOX_CONTROL_TOKEN", "").strip()
    configured_application = os.environ.get("SENTINELX_SANDBOX_APPLICATION_ID", "").strip()
    if not url or len(token) < 32 or not configured_application:
        raise HTTPException(status_code=503, detail="Sandbox control is not configured.")
    try:
        sandbox_application_id = UUID(configured_application)
        control_url = httpx.URL(url)
    except (ValueError, httpx.InvalidURL):
        raise HTTPException(status_code=503, detail="Sandbox configuration is invalid.") from None
    if control_url.scheme not in ("http", "https") or not control_url.host or control_url.userinfo or control_url.query or control_url.fragment:
        raise HTTPException(status_code=503, detail="Sandbox configuration is invalid.")
    if sandbox_application_id != application_id:
        raise HTTPException(status_code=404, detail="Sandbox not configured for this application.")

    kwargs = {"json": payload} if payload is not None else {}
    try:
        response = httpx.request(
            method,
            f"{url}/api/v1/applications/{application_id}/sandbox/{operation}",
            headers={"Authorization": f"Bearer {token}"},
            timeout=10.0,
            follow_redirects=False,
            **kwargs,
        )
    except httpx.RequestError:
        raise HTTPException(status_code=503, detail="Sandbox is unavailable.") from None

    if response.status_code == 409:
        raise HTTPException(status_code=409, detail="Sandbox operation conflicts with its current state.")
    if response.status_code != 200:
        raise HTTPException(status_code=502, detail="Sandbox control returned an unexpected response.")
    try:
        data = response_model.model_validate(response.json())
        if data.application_id != application_id:
            raise ValueError("Application mismatch.")
    except (ValueError, KeyError, TypeError, ValidationError):
        raise HTTPException(status_code=502, detail="Sandbox returned invalid data.") from None
    return data


@router.post("/trigger", response_model=SandboxTriggerResult)
def trigger_sandbox(
    application_id: UUID,
    trigger: SandboxTrigger,
    owner_id: UUID = Depends(get_current_user_id),
):
    return sandbox_request(application_id, owner_id, "POST", "trigger", SandboxTriggerResult, trigger.model_dump(mode="json"))


@router.post("/reset", response_model=SandboxResetResult)
def reset_sandbox(
    application_id: UUID,
    reset: SandboxReset | None = None,
    owner_id: UUID = Depends(get_current_user_id),
):
    return sandbox_request(application_id, owner_id, "POST", "reset", SandboxResetResult, (reset or SandboxReset()).model_dump(mode="json"))


@router.get("/status", response_model=SandboxStatus)
def read_sandbox_status(application_id: UUID, owner_id: UUID = Depends(get_current_user_id)):
    return sandbox_request(application_id, owner_id, "GET", "status", SandboxStatus)
