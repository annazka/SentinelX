import asyncio
import json
from contextlib import suppress
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.encoders import jsonable_encoder
from fastapi.security import HTTPAuthorizationCredentials
from postgrest.exceptions import APIError
from pydantic import BaseModel, Field, SecretStr, ValidationError
from starlette.concurrency import run_in_threadpool

from app.api.sandbox import sandbox_request
from app.auth import get_current_user_id
from app.database import supabase
from app.schemas.agent import AgentStatus
from app.schemas.sandbox import SandboxStatus


router = APIRouter()
POLL_INTERVAL = 3.0
REAUTH_INTERVAL = 60.0
EVENT_TYPES = {
    "agents": ("agent_id", "agent.status_changed"),
    "logs": ("event_id", "log.created"),
    "incidents": ("incident_id", "incident.updated"),
    "actions": ("action_id", "action.updated"),
    "approvals": ("approval_id", "approval.recorded"),
    "verification_results": ("verification_id", "verification.completed"),
}


class DashboardAuth(BaseModel):
    application_id: UUID
    access_token: SecretStr = Field(min_length=1, max_length=8192)


class DashboardHello(BaseModel):
    type: Literal["dashboard.hello"]
    data: DashboardAuth


def load_snapshot(application_id: UUID, owner_id: UUID) -> dict:
    try:
        snapshot = supabase.rpc("get_dashboard_snapshot", {
            "p_application_id": str(application_id), "p_owner_id": str(owner_id),
        }).execute().data
    except (APIError, httpx.HTTPError):
        raise HTTPException(status_code=503, detail="Dashboard data unavailable.") from None
    if not snapshot:
        raise HTTPException(status_code=404, detail="Application not found.")

    snapshot["agents"] = [AgentStatus.model_validate(agent).model_dump(mode="json") for agent in snapshot["agents"]]
    try:
        sandbox = sandbox_request(application_id, owner_id, "GET", "status", SandboxStatus)
        snapshot["sandbox"] = sandbox.model_dump(mode="json")
    except HTTPException:
        snapshot["sandbox"] = None
    return snapshot


def snapshot_changes(previous: dict, current: dict):
    for collection, (identifier, event_type) in EVENT_TYPES.items():
        existing = {item[identifier]: item for item in previous[collection]}
        for item in current[collection]:
            if existing.get(item[identifier]) != item:
                yield event_type, item
    if previous.get("sandbox") != current.get("sandbox"):
        yield "sandbox.updated", {"status": current.get("sandbox")}


async def send_event(socket: WebSocket, application_id: UUID, event_type: str, data: dict):
    await socket.send_json(jsonable_encoder({
        "type": event_type, "event_id": uuid4(), "application_id": application_id,
        "timestamp": datetime.now(timezone.utc), "data": data,
    }))


@router.websocket("/api/v1/ws/dashboard")
async def dashboard_websocket(socket: WebSocket):
    await socket.accept()
    receive_task = None
    try:
        raw = await asyncio.wait_for(socket.receive_text(), timeout=10.0)
        try:
            if len(raw) > 16384:
                raise ValueError("Message too large")
            hello = DashboardHello.model_validate_json(raw)
            credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=hello.data.access_token.get_secret_value())
            owner_id = await run_in_threadpool(get_current_user_id, credentials)
            application_id = hello.data.application_id
            snapshot = await run_in_threadpool(load_snapshot, application_id, owner_id)
        except (ValueError, ValidationError, HTTPException) as error:
            await socket.send_json({"type": "dashboard.error", "data": {
                "code": "backend_unavailable" if isinstance(error, HTTPException) and error.status_code >= 500 else "unauthorized",
            }})
            await socket.close(code=1011 if isinstance(error, HTTPException) and error.status_code >= 500 else 1008)
            return

        await send_event(socket, application_id, "dashboard.ready", {"application_id": application_id})
        await send_event(socket, application_id, "dashboard.snapshot", snapshot)
        loop = asyncio.get_running_loop()
        next_poll = loop.time() + POLL_INTERVAL
        next_auth = loop.time() + REAUTH_INTERVAL
        receive_task = asyncio.create_task(socket.receive_text())

        while True:
            done, _ = await asyncio.wait({receive_task}, timeout=max(0.0, next_poll - loop.time()))
            if done:
                raw = receive_task.result()
                receive_task = asyncio.create_task(socket.receive_text())
                try:
                    message = json.loads(raw) if len(raw) <= 16384 else {}
                    if isinstance(message, dict) and message.get("type") == "dashboard.ping":
                        await send_event(socket, application_id, "dashboard.pong", {})
                    else:
                        await send_event(socket, application_id, "dashboard.error", {"code": "unsupported_type"})
                except ValueError:
                    await send_event(socket, application_id, "dashboard.error", {"code": "invalid_message"})

            if loop.time() < next_poll:
                continue
            try:
                if loop.time() >= next_auth:
                    refreshed_owner = await run_in_threadpool(get_current_user_id, credentials)
                    if refreshed_owner != owner_id:
                        raise HTTPException(status_code=401)
                    next_auth = loop.time() + REAUTH_INTERVAL
                updated = await run_in_threadpool(load_snapshot, application_id, owner_id)
            except HTTPException as error:
                if error.status_code in (401, 403, 404):
                    await send_event(socket, application_id, "dashboard.error", {"code": "unauthorized"})
                    await socket.close(code=1008)
                    return
                if loop.time() >= next_auth:
                    await send_event(socket, application_id, "dashboard.error", {"code": "authentication_unavailable"})
                    await socket.close(code=1011)
                    return
                await send_event(socket, application_id, "dashboard.error", {"code": "backend_unavailable", "retryable": True})
            else:
                for event_type, data in snapshot_changes(snapshot, updated):
                    await send_event(socket, application_id, event_type, data)
                snapshot = updated
            next_poll = loop.time() + POLL_INTERVAL
    except (WebSocketDisconnect, asyncio.TimeoutError):
        if receive_task is None:
            with suppress(RuntimeError, WebSocketDisconnect):
                await socket.close(code=1008)
    finally:
        if receive_task is not None:
            receive_task.cancel()
            with suppress(asyncio.CancelledError, WebSocketDisconnect):
                await receive_task
