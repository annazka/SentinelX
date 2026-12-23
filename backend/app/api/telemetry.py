from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from postgrest.exceptions import APIError
from pydantic import AwareDatetime

from app.api.agents import get_agent_token_hash, require_owned_application
from app.auth import get_current_user_id
from app.database import supabase
from app.redaction import redact_log_text
from app.schemas.telemetry import LogLevel, TelemetryEvent, TelemetryReceipt


router = APIRouter(prefix="/api/v1", tags=["Telemetry"])
LOG_FIELDS = "event_id,application_id,agent_id,timestamp,level,source,message"


@router.post("/telemetry", response_model=TelemetryReceipt, status_code=status.HTTP_201_CREATED)
def receive_telemetry(
    event: TelemetryEvent,
    response: Response,
    token_hash: str = Depends(get_agent_token_hash),
):
    try:
        agent = (
            supabase.table("agents")
            .select("agent_id")
            .eq("agent_id", str(event.agent_id))
            .eq("application_id", str(event.application_id))
            .eq("token_hash", token_hash)
            .is_("revoked_at", "null")
            .limit(1)
            .execute()
        )
    except (APIError, httpx.HTTPError):
        raise HTTPException(status_code=503, detail="Database unavailable.") from None
    if not agent.data:
        raise HTTPException(status_code=401, detail="Invalid or revoked agent token.")

    sanitized = event.model_copy(update={
        "source": redact_log_text(event.source)[:200],
        "message": redact_log_text(event.message)[:65536],
    })
    duplicate = False
    try:
        supabase.table("logs").insert(sanitized.model_dump(mode="json")).execute()
    except APIError as error:
        if error.code != "23505":
            raise HTTPException(status_code=503, detail="Database unavailable.") from None
        try:
            existing = (
                supabase.table("logs")
                .select(LOG_FIELDS)
                .eq("event_id", str(event.event_id))
                .eq("application_id", str(event.application_id))
                .eq("agent_id", str(event.agent_id))
                .limit(1)
                .execute()
            )
        except (APIError, httpx.HTTPError):
            raise HTTPException(status_code=503, detail="Database unavailable.") from None
        if not existing.data or TelemetryEvent.model_validate(existing.data[0]) != sanitized:
            raise HTTPException(status_code=409, detail="Event ID already exists with different data.") from None
        response.status_code = status.HTTP_200_OK
        duplicate = True
    except httpx.HTTPError:
        raise HTTPException(status_code=503, detail="Database unavailable.") from None

    incident_id = None
    if event.level in ("WARNING", "ERROR", "CRITICAL"):
        try:
            incident_id = supabase.rpc("detect_incident_for_event", {"p_event_id": str(event.event_id)}).execute().data
        except (APIError, httpx.HTTPError):
            raise HTTPException(status_code=503, detail="Log saved. Incident detection unavailable; retry this event.") from None
    return TelemetryReceipt(event_id=event.event_id, duplicate=duplicate, incident_id=incident_id)


@router.get("/applications/{application_id}/logs", response_model=list[TelemetryEvent])
def list_logs(
    application_id: UUID,
    owner_id: UUID = Depends(get_current_user_id),
    level: LogLevel | None = None,
    source: str | None = Query(default=None, max_length=200),
    from_timestamp: AwareDatetime | None = None,
    to_timestamp: AwareDatetime | None = None,
    limit: int = Query(default=100, ge=1, le=200),
):
    require_owned_application(application_id, owner_id)
    if from_timestamp and to_timestamp and from_timestamp > to_timestamp:
        raise HTTPException(status_code=422, detail="from_timestamp must precede to_timestamp.")

    try:
        query = supabase.table("logs").select(LOG_FIELDS).eq("application_id", str(application_id))
        if level is not None:
            query = query.eq("level", level)
        if source is not None:
            query = query.eq("source", source)
        if from_timestamp is not None:
            query = query.gte("timestamp", from_timestamp.isoformat())
        if to_timestamp is not None:
            query = query.lte("timestamp", to_timestamp.isoformat())
        return query.order("timestamp", desc=True).limit(limit).execute().data
    except (APIError, httpx.HTTPError):
        raise HTTPException(status_code=503, detail="Database unavailable.") from None
