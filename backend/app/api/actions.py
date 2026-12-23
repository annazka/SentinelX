from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException
from postgrest.exceptions import APIError

from app.api.incidents import get_incident
from app.auth import get_current_user_id
from app.database import supabase
from app.redaction import redact_log_text
from app.schemas.action import ActionRecord, ApprovalReason, ApprovalRecord
from app.schemas.verification import VerificationRecord


router = APIRouter(prefix="/api/v1", tags=["Mitigation policy and approvals"])


@router.get("/incidents/{incident_id}/actions", response_model=list[ActionRecord])
def list_incident_actions(incident_id: UUID, owner_id: UUID = Depends(get_current_user_id)):
    incident = get_incident(incident_id, owner_id)
    try:
        result = (
            supabase.table("mitigation_actions").select("*")
            .eq("incident_id", str(incident_id)).order("created_at", desc=True).execute()
        )
    except (APIError, httpx.HTTPError):
        raise HTTPException(status_code=503, detail="Mitigation database unavailable.") from None
    return [
        {**action, "application_id": incident["application_id"], "agent_id": incident["agent_id"]}
        for action in result.data
    ]


@router.get("/actions/{action_id}", response_model=ActionRecord)
def get_action(action_id: UUID, owner_id: UUID = Depends(get_current_user_id)):
    try:
        result = supabase.table("mitigation_actions").select("*").eq("action_id", str(action_id)).limit(1).execute()
    except (APIError, httpx.HTTPError):
        raise HTTPException(status_code=503, detail="Mitigation database unavailable.") from None
    if not result.data:
        raise HTTPException(status_code=404, detail="Action not found.")
    action = result.data[0]
    try:
        incident = get_incident(UUID(action["incident_id"]), owner_id)
    except HTTPException as error:
        if error.status_code == 404:
            raise HTTPException(status_code=404, detail="Action not found.") from None
        raise
    return {**action, "application_id": incident["application_id"], "agent_id": incident["agent_id"]}


@router.get("/actions/{action_id}/approval", response_model=ApprovalRecord)
def read_approval(action_id: UUID, owner_id: UUID = Depends(get_current_user_id)):
    get_action(action_id, owner_id)
    try:
        result = supabase.table("approvals").select("*").eq("action_id", str(action_id)).limit(1).execute()
    except (APIError, httpx.HTTPError):
        raise HTTPException(status_code=503, detail="Approval database unavailable.") from None
    if not result.data:
        raise HTTPException(status_code=404, detail="Approval not found.")
    return result.data[0]


@router.get("/actions/{action_id}/verification", response_model=VerificationRecord)
def read_verification(action_id: UUID, owner_id: UUID = Depends(get_current_user_id)):
    get_action(action_id, owner_id)
    try:
        result = supabase.table("verification_results").select("*").eq("action_id", str(action_id)).limit(1).execute()
    except (APIError, httpx.HTTPError):
        raise HTTPException(status_code=503, detail="Verification database unavailable.") from None
    if not result.data:
        raise HTTPException(status_code=404, detail="Verification not found.")
    return result.data[0]


def policy_operation(function: str, parameters: dict):
    try:
        result = supabase.rpc(function, parameters).execute().data
    except (APIError, httpx.HTTPError):
        raise HTTPException(status_code=503, detail="Mitigation policy database unavailable.") from None
    if result["state"] == "not_found":
        raise HTTPException(status_code=404, detail="Action not found.")
    if result["state"] == "conflict":
        raise HTTPException(status_code=409, detail="Action is not available for this transition.")
    return result["action"]


@router.post("/actions/{action_id}/validate", response_model=ActionRecord)
def validate_action(action_id: UUID, owner_id: UUID = Depends(get_current_user_id)):
    return policy_operation("validate_mitigation_action", {
        "p_action_id": str(action_id),
        "p_owner_id": str(owner_id),
    })


@router.post("/actions/{action_id}/approve", response_model=ActionRecord)
def approve_action(
    action_id: UUID,
    approval: ApprovalReason,
    owner_id: UUID = Depends(get_current_user_id),
):
    return policy_operation("decide_mitigation_approval", {
        "p_action_id": str(action_id),
        "p_owner_id": str(owner_id),
        "p_decision": "approved",
        "p_reason": redact_log_text(approval.reason) if approval.reason else None,
    })


@router.post("/actions/{action_id}/reject", response_model=ActionRecord)
def reject_action(
    action_id: UUID,
    approval: ApprovalReason,
    owner_id: UUID = Depends(get_current_user_id),
):
    return policy_operation("decide_mitigation_approval", {
        "p_action_id": str(action_id),
        "p_owner_id": str(owner_id),
        "p_decision": "rejected",
        "p_reason": redact_log_text(approval.reason) if approval.reason else None,
    })
