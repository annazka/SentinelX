import asyncio
import json
from contextlib import suppress
from datetime import datetime, timezone
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, HTTPException, Response, WebSocket, WebSocketDisconnect
from fastapi.encoders import jsonable_encoder
from postgrest.exceptions import APIError
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from app.api.agents import agent_heartbeat, hash_agent_token
from app.api.dispatch import claim_action, submit_action_result, submit_verification
from app.api.telemetry import receive_telemetry
from app.database import supabase
from app.schemas.action import ActionClaim, ActionResult
from app.schemas.agent import AgentHeartbeat
from app.schemas.telemetry import TelemetryEvent
from app.schemas.verification import VerificationResult
from app.schemas.websocket import AgentHello, AgentIdentity, WebSocketMessage


router = APIRouter()
HEARTBEAT_TIMEOUT = 120.0
ACTION_POLL_INTERVAL = 3.0
MAX_MESSAGE_LENGTH = 262144


def authenticate_agent(token_hash: str) -> AgentIdentity | None:
    result = (supabase.table("agents").select("application_id,agent_id")
              .eq("token_hash", token_hash).is_("revoked_at", "null").limit(1).execute())
    return AgentIdentity.model_validate(result.data[0]) if result.data else None


async def send_message(socket: WebSocket, message_type: str, data: dict, message_id: UUID | None = None):
    await socket.send_json(jsonable_encoder({
        "type": message_type,
        "message_id": message_id or uuid4(),
        "sent_at": datetime.now(timezone.utc),
        "data": data,
    }))


async def send_error(socket: WebSocket, message_id: UUID | None, code: str, retryable: bool = False):
    await send_message(socket, "error", {"code": code, "retryable": retryable}, message_id)


def matches_identity(payload, identity: AgentIdentity) -> bool:
    return payload.application_id == identity.application_id and payload.agent_id == identity.agent_id


def process_message(message: WebSocketMessage, identity: AgentIdentity, token_hash: str):
    if message.type == "heartbeat":
        heartbeat = AgentHeartbeat.model_validate(message.data)
        if not matches_identity(heartbeat, identity):
            raise HTTPException(status_code=403)
        return agent_heartbeat(heartbeat, token_hash)
    if message.type == "telemetry":
        event = TelemetryEvent.model_validate(message.data)
        if not matches_identity(event, identity):
            raise HTTPException(status_code=403)
        if event.event_id != message.message_id:
            raise HTTPException(status_code=422, detail="Telemetry ID must equal message ID.")
        return receive_telemetry(event, Response(status_code=201), token_hash)
    if message.type == "action.result":
        result = ActionResult.model_validate(message.data)
        return submit_action_result(result.action_id, result, token_hash)
    if message.type == "action.verification":
        result = VerificationResult.model_validate(message.data)
        return submit_verification(result.action_id, result, token_hash)
    raise HTTPException(status_code=400, detail="Unsupported message type.")


def parse_message(raw: str) -> WebSocketMessage:
    if len(raw) > MAX_MESSAGE_LENGTH:
        raise HTTPException(status_code=413)
    return WebSocketMessage.model_validate_json(raw)


def correlation_id(raw: str) -> UUID | None:
    if len(raw) > MAX_MESSAGE_LENGTH:
        return None
    try:
        value = json.loads(raw)
        return UUID(value["message_id"])
    except (ValueError, KeyError, TypeError):
        return None


@router.websocket("/api/v1/agents/ws")
async def agent_websocket(socket: WebSocket):
    scheme, _, token = (socket.headers.get("authorization") or "").partition(" ")
    if scheme.lower() != "bearer" or not token.startswith("sx_") or len(token) > 128:
        await socket.close(code=1008)
        return
    token_hash = hash_agent_token(token)
    try:
        identity = await run_in_threadpool(authenticate_agent, token_hash)
    except (APIError, httpx.HTTPError, ValidationError):
        await socket.close(code=1011)
        return
    if identity is None:
        await socket.close(code=1008)
        return

    await socket.accept()
    receive_task = None
    loop = asyncio.get_running_loop()
    try:
        raw = await asyncio.wait_for(socket.receive_text(), timeout=10.0)
        try:
            hello_message = parse_message(raw)
            hello = AgentHello.model_validate(hello_message.data)
        except (ValidationError, HTTPException):
            await send_error(socket, correlation_id(raw), "invalid_hello")
            await socket.close(code=1008)
            return
        if hello_message.type != "agent.hello" or not matches_identity(hello, identity):
            await send_error(socket, hello_message.message_id, "identity_mismatch")
            await socket.close(code=1008)
            return

        await send_message(socket, "agent.ready", identity.model_dump(mode="json"), hello_message.message_id)
        last_heartbeat = loop.time()
        has_heartbeat = False
        next_poll = loop.time()
        last_dispatched_id = None
        receive_task = asyncio.create_task(socket.receive_text())

        while loop.time() - last_heartbeat < HEARTBEAT_TIMEOUT:
            timeout = min(ACTION_POLL_INTERVAL, max(0.0, HEARTBEAT_TIMEOUT - (loop.time() - last_heartbeat)))
            done, _ = await asyncio.wait({receive_task}, timeout=timeout)
            if done:
                raw = receive_task.result()
                receive_task = asyncio.create_task(socket.receive_text())
                try:
                    message = parse_message(raw)
                except ValidationError:
                    await send_error(socket, correlation_id(raw), "invalid_message")
                    continue
                except HTTPException:
                    await socket.close(code=1009)
                    return

                try:
                    result = await run_in_threadpool(process_message, message, identity, token_hash)
                except ValidationError:
                    await send_error(socket, message.message_id, "invalid_payload")
                except HTTPException as error:
                    code = {400: "unsupported_type", 401: "invalid_agent_token", 403: "identity_mismatch",
                            409: "conflict", 422: "invalid_payload"}.get(error.status_code, "backend_unavailable")
                    await send_error(socket, message.message_id, code, error.status_code >= 500)
                    if error.status_code == 401:
                        await send_message(socket, "agent.stop", {"reason": "invalid_agent_token"})
                        await socket.close(code=1008)
                        return
                else:
                    if message.type == "heartbeat":
                        last_heartbeat = loop.time()
                        has_heartbeat = True
                    await send_message(socket, "ack", {"result": result}, message.message_id)

            if has_heartbeat and loop.time() >= next_poll:
                next_poll = loop.time() + ACTION_POLL_INTERVAL
                try:
                    dispatch = await run_in_threadpool(claim_action, ActionClaim(**identity.model_dump()), token_hash)
                except HTTPException as error:
                    if error.status_code == 401:
                        await send_message(socket, "agent.stop", {"reason": "invalid_agent_token"})
                        await socket.close(code=1008)
                        return
                else:
                    action = dispatch.action
                    if action is not None and action.action_id != last_dispatched_id:
                        await send_message(socket, "action.dispatch", action.model_dump(mode="json"))
                        last_dispatched_id = action.action_id

        await send_message(socket, "agent.stop", {"reason": "heartbeat_timeout"})
        await socket.close(code=1008)
    except (WebSocketDisconnect, asyncio.TimeoutError):
        if receive_task is None:
            with suppress(RuntimeError, WebSocketDisconnect):
                await socket.close(code=1008)
    finally:
        if receive_task is not None:
            receive_task.cancel()
            with suppress(asyncio.CancelledError, WebSocketDisconnect):
                await receive_task
