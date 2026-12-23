import hashlib
import secrets
from datetime import datetime, timezone
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from postgrest.exceptions import APIError

from app.auth import get_current_user_id
from app.database import supabase
from app.schemas.agent import AgentHeartbeat, AgentRegistration, AgentStatus


router = APIRouter(prefix="/api/v1", tags=["Agents"])
agent_bearer = HTTPBearer(scheme_name="AgentBearer", auto_error=False)
AGENT_STATUS_FIELDS = "application_id,agent_id,status,last_seen_at,revoked_at"


def hash_agent_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def get_agent_token_hash(
    credentials: HTTPAuthorizationCredentials | None = Depends(agent_bearer),
) -> str:
    if credentials is None or not credentials.credentials.startswith("sx_") or len(credentials.credentials) > 128:
        raise HTTPException(
            status_code=401,
            detail="A valid agent token is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return hash_agent_token(credentials.credentials)


def require_owned_application(application_id: UUID, owner_id: UUID) -> None:
    try:
        result = (
            supabase.table("applications")
            .select("application_id")
            .eq("application_id", str(application_id))
            .eq("owner_id", str(owner_id))
            .limit(1)
            .execute()
        )
    except (APIError, httpx.HTTPError):
        raise HTTPException(status_code=503, detail="Database unavailable.") from None
    if not result.data:
        raise HTTPException(status_code=404, detail="Application not found.")


@router.post(
    "/applications/{application_id}/agents",
    response_model=AgentRegistration,
    status_code=status.HTTP_201_CREATED,
)
def register_agent(application_id: UUID, owner_id: UUID = Depends(get_current_user_id)):
    require_owned_application(application_id, owner_id)
    token = f"sx_{secrets.token_urlsafe(32)}"
    try:
        result = supabase.table("agents").insert({
            "application_id": str(application_id),
            "token_hash": hash_agent_token(token),
        }).execute()
    except (APIError, httpx.HTTPError):
        raise HTTPException(status_code=503, detail="Database unavailable.") from None
    return {**result.data[0], "token": token}


@router.get("/applications/{application_id}/agents", response_model=list[AgentStatus])
def list_agents(application_id: UUID, owner_id: UUID = Depends(get_current_user_id)):
    require_owned_application(application_id, owner_id)
    try:
        result = (
            supabase.table("agents")
            .select(AGENT_STATUS_FIELDS)
            .eq("application_id", str(application_id))
            .order("created_at", desc=True)
            .execute()
        )
    except (APIError, httpx.HTTPError):
        raise HTTPException(status_code=503, detail="Database unavailable.") from None
    return result.data


@router.post("/agents/heartbeat", response_model=AgentStatus)
def agent_heartbeat(
    heartbeat: AgentHeartbeat,
    token_hash: str = Depends(get_agent_token_hash),
):
    try:
        result = (
            supabase.table("agents")
            .update({
                "status": heartbeat.status,
                "last_seen_at": datetime.now(timezone.utc).isoformat(),
            })
            .eq("agent_id", str(heartbeat.agent_id))
            .eq("application_id", str(heartbeat.application_id))
            .eq("token_hash", token_hash)
            .is_("revoked_at", "null")
            .execute()
        )
    except (APIError, httpx.HTTPError):
        raise HTTPException(status_code=503, detail="Database unavailable.") from None
    if not result.data:
        raise HTTPException(status_code=401, detail="Invalid or revoked agent token.")
    return result.data[0]


@router.post("/applications/{application_id}/agents/{agent_id}/rotate", response_model=AgentRegistration)
def rotate_agent_token(
    application_id: UUID,
    agent_id: UUID,
    owner_id: UUID = Depends(get_current_user_id),
):
    require_owned_application(application_id, owner_id)
    token = f"sx_{secrets.token_urlsafe(32)}"
    try:
        result = (
            supabase.table("agents")
            .update({"token_hash": hash_agent_token(token), "status": "offline"})
            .eq("application_id", str(application_id))
            .eq("agent_id", str(agent_id))
            .is_("revoked_at", "null")
            .execute()
        )
    except (APIError, httpx.HTTPError):
        raise HTTPException(status_code=503, detail="Database unavailable.") from None
    if not result.data:
        raise HTTPException(status_code=404, detail="Active agent not found.")
    return {**result.data[0], "token": token}


@router.post("/applications/{application_id}/agents/{agent_id}/revoke", response_model=AgentStatus)
def revoke_agent_token(
    application_id: UUID,
    agent_id: UUID,
    owner_id: UUID = Depends(get_current_user_id),
):
    require_owned_application(application_id, owner_id)
    try:
        result = (
            supabase.table("agents")
            .update({"revoked_at": datetime.now(timezone.utc).isoformat(), "status": "offline"})
            .eq("application_id", str(application_id))
            .eq("agent_id", str(agent_id))
            .is_("revoked_at", "null")
            .execute()
        )
    except (APIError, httpx.HTTPError):
        raise HTTPException(status_code=503, detail="Database unavailable.") from None
    if not result.data:
        raise HTTPException(status_code=404, detail="Active agent not found.")
    return result.data[0]
