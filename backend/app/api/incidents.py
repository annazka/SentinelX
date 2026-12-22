from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from postgrest.exceptions import APIError

from app.api.agents import require_owned_application
from app.auth import get_current_user_id
from app.database import supabase
from app.schemas.incident import Incident, IncidentStatus


router = APIRouter(prefix="/api/v1/incidents", tags=["Incidents"])


@router.get("", response_model=list[Incident])
def list_incidents(
    owner_id: UUID = Depends(get_current_user_id),
    application_id: UUID | None = None,
    status: IncidentStatus | None = None,
    limit: int = Query(default=100, ge=1, le=200),
):
    try:
        if application_id is not None:
            require_owned_application(application_id, owner_id)
            application_ids = [str(application_id)]
        else:
            applications = supabase.table("applications").select("application_id").eq("owner_id", str(owner_id)).execute()
            application_ids = [application["application_id"] for application in applications.data]
        if not application_ids:
            return []

        query = supabase.table("incidents").select("*").in_("application_id", application_ids)
        if status is not None:
            query = query.eq("status", status)
        return query.order("detected_at", desc=True).limit(limit).execute().data
    except (APIError, httpx.HTTPError):
        raise HTTPException(status_code=503, detail="Database unavailable.") from None


@router.get("/{incident_id}", response_model=Incident)
def get_incident(incident_id: UUID, owner_id: UUID = Depends(get_current_user_id)):
    try:
        result = supabase.table("incidents").select("*").eq("incident_id", str(incident_id)).limit(1).execute()
    except (APIError, httpx.HTTPError):
        raise HTTPException(status_code=503, detail="Database unavailable.") from None
    if not result.data:
        raise HTTPException(status_code=404, detail="Incident not found.")

    incident = result.data[0]
    try:
        require_owned_application(UUID(incident["application_id"]), owner_id)
    except HTTPException as error:
        if error.status_code == 404:
            raise HTTPException(status_code=404, detail="Incident not found.") from None
        raise
    return incident
