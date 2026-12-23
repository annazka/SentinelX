from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException
from postgrest.exceptions import APIError

from app.api.agents import get_agent_token_hash
from app.database import supabase
from app.redaction import redact_log_text
from app.schemas.action import ActionClaim, ActionDispatch, ActionRecord, ActionResult
from app.schemas.verification import VerificationRecord, VerificationResult


router = APIRouter(prefix="/api/v1/agents/actions", tags=["Agent action dispatch"])


def dispatch_operation(function: str, parameters: dict, result_key: str = "action"):
    try:
        result = supabase.rpc(function, parameters).execute().data
    except (APIError, httpx.HTTPError):
        raise HTTPException(status_code=503, detail="Action dispatch database unavailable.") from None
    if result["state"] == "unauthorized":
        raise HTTPException(status_code=401, detail="Invalid or revoked agent token.")
    if result["state"] == "heartbeat_required":
        raise HTTPException(status_code=409, detail="Send a current heartbeat before claiming actions.")
    if result["state"] == "conflict":
        raise HTTPException(status_code=409, detail="Action is not available for this execution transition.")
    return result[result_key]


@router.post("/claim", response_model=ActionDispatch)
def claim_action(claim: ActionClaim, token_hash: str = Depends(get_agent_token_hash)):
    action = dispatch_operation("claim_next_mitigation_action", {
        "p_application_id": str(claim.application_id),
        "p_agent_id": str(claim.agent_id),
        "p_token_hash": token_hash,
    })
    return ActionDispatch(action=action)


@router.post("/{action_id}/result", response_model=ActionRecord)
def submit_action_result(
    action_id: UUID,
    result: ActionResult,
    token_hash: str = Depends(get_agent_token_hash),
):
    if result.action_id != action_id:
        raise HTTPException(status_code=422, detail="Action ID in the body does not match the URL.")
    return dispatch_operation("record_mitigation_action_result", {
        "p_action_id": str(action_id),
        "p_token_hash": token_hash,
        "p_status": result.status,
        "p_evidence": [redact_log_text(evidence)[:1000] for evidence in result.evidence],
    })


@router.post("/{action_id}/verification", response_model=VerificationRecord)
def submit_verification(
    action_id: UUID,
    verification: VerificationResult,
    token_hash: str = Depends(get_agent_token_hash),
):
    if verification.action_id != action_id:
        raise HTTPException(status_code=422, detail="Action ID in the body does not match the URL.")
    checks = [
        {
            **check.model_dump(),
            "name": redact_log_text(check.name)[:200],
            "evidence": redact_log_text(check.evidence)[:1000],
        }
        for check in verification.checks
    ]
    return dispatch_operation("record_mitigation_verification", {
        "p_action_id": str(action_id),
        "p_token_hash": token_hash,
        "p_reported_passed": verification.passed,
        "p_checks": checks,
    }, result_key="verification")
