import os
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from postgrest.exceptions import APIError

from app.auth import get_current_user_id
from app.autopilot_config import autopilot_application_ids
from app.database import supabase
from app.schemas.application import Application, ApplicationCreate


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
            .select("application_id,name,created_at")
            .eq("owner_id", str(owner_id))
            .order("created_at", desc=True)
            .execute()
        )
    except (APIError, httpx.HTTPError):
        raise HTTPException(status_code=503, detail="Database unavailable.") from None

    enabled = autopilot_application_ids()
    retired = os.getenv("SENTINELX_RETIRED_APPLICATION_ID") or os.getenv("SENTINELX_SANDBOX_APPLICATION_ID")
    return [
        {**row, "autopilot": row["application_id"] in enabled}
        for row in result.data if row["application_id"] != retired
    ]
