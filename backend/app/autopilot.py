import asyncio
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import HTTPException
from postgrest.exceptions import APIError
from starlette.concurrency import run_in_threadpool

from app.api.actions import validate_action
from app.api.analysis import start_analysis
from app.autopilot_config import autopilot_application_ids
from app.database import supabase


logger = logging.getLogger(__name__)


def analysis_due(runs: list[dict], now: datetime) -> bool:
    if not runs:
        return True
    if len(runs) >= 3:
        return False
    latest = runs[0]
    if latest["status"] == "running":
        return datetime.fromisoformat(latest["started_at"]) <= now - timedelta(minutes=10)
    if latest["status"] == "failed":
        finished = datetime.fromisoformat(latest["finished_at"] or latest["started_at"])
        return finished <= now - timedelta(seconds=20 * len(runs))
    return False


def process_application(application_id: str, server_authorized: bool = True) -> None:
    application = supabase.table("applications").select("owner_id").eq(
        "application_id", application_id
    ).maybe_single().execute().data
    if not application:
        return
    owner_id = UUID(application["owner_id"])
    incidents = supabase.table("incidents").select("incident_id,status").eq(
        "application_id", application_id
    ).in_("status", ["detected", "investigating", "awaiting_approval"]).order(
        "detected_at", desc=True
    ).limit(50).execute().data
    for incident in incidents:
        incident_id = incident["incident_id"]
        try:
            if incident["status"] in {"detected", "investigating"}:
                runs = supabase.table("agent_runs").select("status,started_at,finished_at").eq(
                    "incident_id", incident_id
                ).order("started_at", desc=True).limit(3).execute().data
                if analysis_due(runs, datetime.now(timezone.utc)):
                    start_analysis(UUID(incident_id), owner_id)
            actions = supabase.table("mitigation_actions").select("action_id,status").eq(
                "incident_id", incident_id
            ).in_("status", ["proposed", "awaiting_approval"]).execute().data
            for action in actions:
                action_id = action["action_id"]
                if action["status"] == "proposed":
                    validate_action(UUID(action_id), owner_id)
                rpc = "authorize_autopilot_action" if server_authorized else "authorize_enabled_application_action"
                supabase.rpc(rpc, {
                    "p_action_id": action_id,
                    "p_application_id": application_id,
                }).execute()
        except HTTPException as error:
            if error.status_code != 409:
                logger.warning("Autopilot incident %s returned HTTP %s", incident_id, error.status_code)


def enabled_applications() -> tuple[str, ...]:
    try:
        result = supabase.table("applications").select("application_id").eq("autopilot_enabled", True).execute()
    except APIError as error:
        if error.code in {"42703", "PGRST204"}:
            return ()
        raise
    retired = os.getenv("SENTINELX_RETIRED_APPLICATION_ID") or os.getenv("SENTINELX_SANDBOX_APPLICATION_ID")
    return tuple(row["application_id"] for row in result.data if row["application_id"] != retired)


async def run_autopilot(application_ids: tuple[str, ...]) -> None:
    while True:
        try:
            opted_in = await run_in_threadpool(enabled_applications)
        except Exception:
            logger.exception("Unable to load application Autopilot settings")
            opted_in = ()
        for application_id in dict.fromkeys((*application_ids, *opted_in)):
            try:
                await run_in_threadpool(process_application, application_id, application_id in application_ids)
            except Exception:
                logger.exception("Autopilot cycle failed for application %s", application_id)
        await asyncio.sleep(5)


@asynccontextmanager
async def autopilot_lifespan(_app):
    application_ids = autopilot_application_ids()
    task = asyncio.create_task(run_autopilot(application_ids))
    try:
        yield
    finally:
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
