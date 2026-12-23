import os
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException
from google.genai._interactions_errors import APIError as GeminiAPIError, APITimeoutError
from postgrest.exceptions import APIError

from app.ai.engine import analyze_incident
from app.api.incidents import get_incident
from app.api.telemetry import LOG_FIELDS
from app.auth import get_current_user_id
from app.database import supabase
from app.schemas.analysis import AnalysisRun
from app.schemas.incident import Incident
from app.schemas.telemetry import TelemetryEvent


router = APIRouter(prefix="/api/v1/incidents", tags=["Incident analysis"])


def mark_failed(run_id: str, failure_code: str) -> None:
    try:
        supabase.rpc("fail_incident_analysis", {"p_run_id": run_id, "p_failure_code": failure_code}).execute()
    except (APIError, httpx.HTTPError):
        raise HTTPException(status_code=503, detail="Unable to record analysis failure. Retry after the active run expires.") from None


@router.post("/{incident_id}/analyze", response_model=AnalysisRun)
def start_analysis(incident_id: UUID, owner_id: UUID = Depends(get_current_user_id)):
    incident = Incident.model_validate(get_incident(incident_id, owner_id))
    if not os.environ.get("GEMINI_API_KEY", "").strip():
        raise HTTPException(status_code=503, detail="Gemini is not configured.")

    try:
        claim = supabase.rpc("claim_incident_analysis", {
            "p_incident_id": str(incident_id),
            "p_owner_id": str(owner_id),
        }).execute().data
    except (APIError, httpx.HTTPError):
        raise HTTPException(status_code=503, detail="Analysis database unavailable.") from None

    if not claim["claimed"]:
        if claim["state"] == "succeeded":
            return claim["run"]
        if claim["state"] == "not_found":
            raise HTTPException(status_code=404, detail="Incident not found.")
        raise HTTPException(status_code=409, detail="Analysis is already running or incident is unavailable.")

    run_id = claim["run"]["run_id"]
    try:
        if not incident.evidence_event_ids:
            raise ValueError("No incident evidence.")
        logs = (
            supabase.table("logs")
            .select(LOG_FIELDS)
            .eq("application_id", str(incident.application_id))
            .eq("agent_id", str(incident.agent_id))
            .in_("event_id", [str(event_id) for event_id in incident.evidence_event_ids[:20]])
            .order("timestamp")
            .execute()
        )
        evidence = [TelemetryEvent.model_validate(row) for row in logs.data]
        analysis = analyze_incident(incident, evidence)
    except (APIError, httpx.HTTPError):
        mark_failed(run_id, "database_unavailable")
        raise HTTPException(status_code=503, detail="Analysis evidence unavailable.") from None
    except APITimeoutError:
        mark_failed(run_id, "gemini_timeout")
        raise HTTPException(status_code=504, detail="Gemini analysis timed out. Retry the incident.") from None
    except GeminiAPIError as error:
        if error.status_code == 429:
            mark_failed(run_id, "gemini_rate_limited")
            raise HTTPException(status_code=429, detail="Gemini quota is exhausted. Retry when the quota is available.") from None
        mark_failed(run_id, "gemini_api_error")
        raise HTTPException(status_code=502, detail="Gemini API unavailable. Retry the incident.") from None
    except Exception:
        mark_failed(run_id, "analysis_failed")
        raise HTTPException(status_code=502, detail="Analysis failed. Review the AI configuration or retry.") from None

    try:
        return supabase.rpc("complete_incident_analysis", {
            "p_run_id": run_id,
            "p_analysis": analysis.model_dump(mode="json"),
        }).execute().data
    except (APIError, httpx.HTTPError):
        mark_failed(run_id, "persistence_failed")
        raise HTTPException(status_code=503, detail="Analysis result could not be saved. Retry the incident.") from None


@router.get("/{incident_id}/analysis", response_model=AnalysisRun)
def read_analysis(incident_id: UUID, owner_id: UUID = Depends(get_current_user_id)):
    get_incident(incident_id, owner_id)
    try:
        result = (
            supabase.table("agent_runs")
            .select("run_id,incident_id,status,analysis,started_at,finished_at")
            .eq("incident_id", str(incident_id))
            .order("started_at", desc=True)
            .limit(1)
            .execute()
        )
    except (APIError, httpx.HTTPError):
        raise HTTPException(status_code=503, detail="Analysis database unavailable.") from None
    if not result.data:
        raise HTTPException(status_code=404, detail="Analysis run not found.")
    return result.data[0]
