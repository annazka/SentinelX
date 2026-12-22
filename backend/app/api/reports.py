from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException
from postgrest.exceptions import APIError

from app.api.incidents import get_incident
from app.api.telemetry import LOG_FIELDS
from app.auth import get_current_user_id
from app.database import supabase
from app.schemas.incident import Incident
from app.schemas.report import EvidenceLog, IncidentMetrics, IncidentReport, TimelineEvent


router = APIRouter(prefix="/api/v1/incidents", tags=["Incident reports"])


def build_timeline(incident: Incident) -> list[TimelineEvent]:
    try:
        rows = (
            supabase.table("audit_logs")
            .select("audit_id,timestamp,event_type,actor_type,actor_id,details")
            .eq("application_id", str(incident.application_id))
            .eq("incident_id", str(incident.incident_id))
            .order("timestamp")
            .execute().data
        )
    except (APIError, httpx.HTTPError):
        raise HTTPException(status_code=503, detail="Audit database unavailable.") from None

    events = [TimelineEvent.model_validate(row) for row in rows]
    if not any(event.event_type == "incident_detected" for event in events):
        events.append(TimelineEvent(
            timestamp=incident.detected_at,
            event_type="incident_detected",
            actor_type="system",
            details={"scenario": incident.scenario},
        ))
    return sorted(events, key=lambda event: event.timestamp)


@router.get("/{incident_id}/timeline", response_model=list[TimelineEvent])
def read_timeline(incident_id: UUID, owner_id: UUID = Depends(get_current_user_id)):
    incident = Incident.model_validate(get_incident(incident_id, owner_id))
    return build_timeline(incident)


@router.get("/{incident_id}/report", response_model=IncidentReport)
def read_report(incident_id: UUID, owner_id: UUID = Depends(get_current_user_id)):
    incident = Incident.model_validate(get_incident(incident_id, owner_id))
    try:
        evidence = []
        if incident.evidence_event_ids:
            logs = (
                supabase.table("logs")
                .select(f"{LOG_FIELDS},received_at")
                .eq("application_id", str(incident.application_id))
                .eq("agent_id", str(incident.agent_id))
                .in_("event_id", [str(event_id) for event_id in incident.evidence_event_ids[:100]])
                .order("received_at")
                .execute().data
            )
            evidence = [EvidenceLog.model_validate(log) for log in logs]

        runs = (
            supabase.table("agent_runs").select("*").eq("incident_id", str(incident_id))
            .order("started_at").execute().data
        )
        actions = (
            supabase.table("mitigation_actions").select("*").eq("incident_id", str(incident_id))
            .order("created_at").execute().data
        )
        action_ids = [action["action_id"] for action in actions]
        approvals = []
        verifications = []
        if action_ids:
            approvals = supabase.table("approvals").select("*").in_("action_id", action_ids).order("timestamp").execute().data
            verifications = supabase.table("verification_results").select("*").in_("action_id", action_ids).order("timestamp").execute().data
    except (APIError, httpx.HTTPError):
        raise HTTPException(status_code=503, detail="Incident report data unavailable.") from None

    detection_seconds = None
    if evidence:
        detection_seconds = max(0.0, (incident.detected_at - min(log.received_at for log in evidence)).total_seconds())
    recovery_seconds = None
    if incident.resolved_at is not None:
        recovery_seconds = max(0.0, (incident.resolved_at - incident.detected_at).total_seconds())

    return IncidentReport(
        incident=incident,
        metrics=IncidentMetrics(
            detection_seconds=detection_seconds,
            recovery_seconds=recovery_seconds,
            evidence_count=len(incident.evidence_event_ids),
            included_evidence_count=len(evidence),
        ),
        evidence=evidence,
        analysis_runs=runs,
        actions=[{**action, "application_id": incident.application_id, "agent_id": incident.agent_id} for action in actions],
        approvals=approvals,
        verification_results=verifications,
        timeline=build_timeline(incident),
    )
