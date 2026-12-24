import os
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from postgrest.exceptions import APIError

from app.auth import get_current_user_id
from app.autopilot_config import autopilot_application_ids
from app.database import supabase
from app.schemas.application import Application, ApplicationCreate, AutopilotSetting


router = APIRouter(prefix="/api/v1/applications", tags=["Applications"])


@router.post("", response_model=Application, status_code=status.HTTP_201_CREATED)
def create_application(
    application: ApplicationCreate,
    owner_id: UUID = Depends(get_current_user_id),
):
    try:
        result = (
            supabase.table("applications")
            .insert({"owner_id": str(owner_id), "name": application.name})
            .execute()
        )
    except (APIError, httpx.HTTPError):
        raise HTTPException(status_code=503, detail="Database unavailable.") from None

    return result.data[0]


@router.get("", response_model=list[Application])
def list_applications(owner_id: UUID = Depends(get_current_user_id)):
    try:
        result = (
            supabase.table("applications")
            .select("*")
            .eq("owner_id", str(owner_id))
            .order("created_at", desc=True)
            .execute()
        )
    except (APIError, httpx.HTTPError):
        raise HTTPException(status_code=503, detail="Database unavailable.") from None

    enabled = autopilot_application_ids()
    retired = os.getenv("SENTINELX_RETIRED_APPLICATION_ID") or os.getenv("SENTINELX_SANDBOX_APPLICATION_ID")
    return [
        {**row, "autopilot": row["application_id"] in enabled or bool(row.get("autopilot_enabled"))}
        for row in result.data if row["application_id"] != retired
    ]


@router.post("/{application_id}/autopilot", response_model=Application)
def set_autopilot(application_id: UUID, setting: AutopilotSetting, owner_id: UUID = Depends(get_current_user_id)):
    identifier = str(application_id)
    retired = os.getenv("SENTINELX_RETIRED_APPLICATION_ID") or os.getenv("SENTINELX_SANDBOX_APPLICATION_ID")
    if identifier == retired:
        raise HTTPException(status_code=404, detail="Application not found.")
    if not setting.enabled and identifier in autopilot_application_ids():
        raise HTTPException(status_code=409, detail="Autopilot is enabled by the server configuration.")
    if setting.enabled and not setting.actions:
        raise HTTPException(status_code=422, detail="At least one configured mitigation is required.")
    try:
        result = supabase.table("applications").update({
            "autopilot_enabled": setting.enabled,
            "autopilot_actions": list(dict.fromkeys(setting.actions)) if setting.enabled else [],
        }).eq(
            "application_id", identifier
        ).eq("owner_id", str(owner_id)).execute()
    except (APIError, httpx.HTTPError):
        raise HTTPException(status_code=503, detail="Application Autopilot settings unavailable.") from None
    if not result.data:
        raise HTTPException(status_code=404, detail="Application not found.")
    return {**result.data[0], "autopilot": setting.enabled or identifier in autopilot_application_ids()}
