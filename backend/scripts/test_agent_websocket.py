"""Verify the agent WebSocket using a disposable real Supabase agent."""

import json
from datetime import datetime, timezone
from getpass import getpass
from pathlib import Path
from uuid import UUID, uuid4

import httpx
from dotenv import dotenv_values
from supabase import create_client
from supabase_auth.errors import AuthError
from websockets.exceptions import InvalidStatus
from websockets.sync.client import connect

from test_agents import expect


def envelope(message_type, data, message_id=None):
    return {
        "type": message_type,
        "message_id": str(message_id or uuid4()),
        "sent_at": datetime.now(timezone.utc).isoformat(),
        "data": data,
    }


def exchange(socket, message, expected_type):
    socket.send(json.dumps(message))
    response = json.loads(socket.recv(timeout=30))
    if response["type"] != expected_type or response["message_id"] != message["message_id"]:
        raise SystemExit(f"Unexpected WebSocket response for {message['type']}.")
    print(f"{message['type']}: {expected_type}")
    return response["data"]


def main():
    try:
        health = httpx.get("http://127.0.0.1:8000/health", timeout=5.0)
        health.raise_for_status()
    except httpx.HTTPError:
        raise SystemExit("Start FastAPI at http://127.0.0.1:8000 before running this check.") from None

    config = dotenv_values(Path(__file__).resolve().parents[1] / ".env")
    url = config.get("SUPABASE_URL")
    key = config.get("SUPABASE_PUBLISHABLE_KEY")
    email = input("Supabase test user email: ").strip()
    password = getpass("Supabase test user password: ")
    try:
        application_id = str(UUID(input("Sandbox application ID: ").strip()))
    except ValueError:
        raise SystemExit("Enter a valid application UUID.") from None
    try:
        session = create_client(url, key).auth.sign_in_with_password({"email": email, "password": password}).session
    except AuthError:
        raise SystemExit("Login failed. Check the email and password.") from None
    if session is None:
        raise SystemExit("Supabase did not return a user session.")

    headers = {"Authorization": f"Bearer {session.access_token}"}
    agent_path = f"/api/v1/applications/{application_id}/agents"
    with httpx.Client(base_url="http://127.0.0.1:8000", headers=headers, timeout=30.0) as api:
        agent = expect(api.post(agent_path), 201, "Register WebSocket test agent")
        identity = {"application_id": application_id, "agent_id": agent["agent_id"]}
        try:
            with connect("ws://127.0.0.1:8000/api/v1/agents/ws", additional_headers={"Authorization": f"Bearer {agent['token']}"}, open_timeout=15) as socket:
                ready = exchange(socket, envelope("agent.hello", {**identity, "agent_version": "smoke-test"}), "agent.ready")
                if ready != identity:
                    raise SystemExit("Server returned an unexpected agent identity.")
                heartbeat = {**identity, "timestamp": datetime.now(timezone.utc).isoformat(), "status": "healthy"}
                exchange(socket, envelope("heartbeat", heartbeat), "ack")

                event_id = uuid4()
                event = {**identity, "event_id": str(event_id), "timestamp": datetime.now(timezone.utc).isoformat(),
                         "level": "INFO", "source": "websocket-smoke-test", "message": "Synthetic WebSocket telemetry"}
                message = envelope("telemetry", event, event_id)
                first = exchange(socket, message, "ack")["result"]
                repeated = exchange(socket, message, "ack")["result"]
                if first["duplicate"] or not repeated["duplicate"]:
                    raise SystemExit("WebSocket telemetry deduplication failed.")
                logs = expect(api.get(f"/api/v1/applications/{application_id}/logs", params={"source": event["source"]}), 200, "Read WebSocket telemetry")
                if not any(log["event_id"] == str(event_id) for log in logs):
                    raise SystemExit("Telemetry was not persisted.")
                print("WebSocket telemetry deduplication: OK")
        finally:
            expect(api.post(f"{agent_path}/{agent['agent_id']}/revoke"), 200, "Revoke test agent")

        try:
            with connect("ws://127.0.0.1:8000/api/v1/agents/ws", additional_headers={"Authorization": f"Bearer {agent['token']}"}, open_timeout=10):
                raise SystemExit("Revoked agent unexpectedly connected.")
        except InvalidStatus as error:
            if error.response.status_code != 403:
                raise
            print("Revoked agent connection rejected: OK")
    print("Agent WebSocket API: PASS")


if __name__ == "__main__":
    main()
