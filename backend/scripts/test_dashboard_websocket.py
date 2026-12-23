"""Verify scoped dashboard snapshots and live agent/log events."""

import json
import time
from datetime import datetime, timezone
from getpass import getpass
from pathlib import Path
from uuid import UUID, uuid4

import httpx
from dotenv import dotenv_values
from supabase import create_client
from supabase_auth.errors import AuthError
from websockets.sync.client import connect

from test_agents import expect


def main():
    try:
        httpx.get("http://127.0.0.1:8000/health", timeout=5).raise_for_status()
    except httpx.HTTPError:
        raise SystemExit("Start FastAPI on port 8000 before running this check.") from None

    config = dotenv_values(Path(__file__).resolve().parents[1] / ".env")
    email = input("Supabase test user email: ").strip()
    password = getpass("Supabase test user password: ")
    try:
        application_id = str(UUID(input("Sandbox application ID: ").strip()))
    except ValueError:
        raise SystemExit("Enter a valid application UUID.") from None
    try:
        session = create_client(config["SUPABASE_URL"], config["SUPABASE_PUBLISHABLE_KEY"]).auth.sign_in_with_password({
            "email": email, "password": password,
        }).session
    except AuthError:
        raise SystemExit("Login failed. Check the email and password.") from None
    if session is None:
        raise SystemExit("Supabase did not return a user session.")

    url = "ws://127.0.0.1:8000/api/v1/ws/dashboard"
    hello = {"type": "dashboard.hello", "data": {"application_id": application_id, "access_token": session.access_token}}
    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=30,
                      headers={"Authorization": f"Bearer {session.access_token}"}) as api:
        with connect(url, open_timeout=15, max_size=8 * 1024 * 1024) as socket:
            socket.send(json.dumps(hello))
            ready = json.loads(socket.recv(timeout=30))
            if ready["type"] != "dashboard.ready":
                raise SystemExit(f"Dashboard connection failed: {ready['data'].get('code', 'unknown')}.")
            snapshot = json.loads(socket.recv(timeout=30))
            if snapshot["type"] != "dashboard.snapshot" or snapshot["data"]["application"]["application_id"] != application_id:
                raise SystemExit("Dashboard snapshot was missing or used the wrong application.")
            if any("token" in agent or "token_hash" in agent for agent in snapshot["data"]["agents"]):
                raise SystemExit("Agent credentials were exposed in the snapshot.")
            print("Dashboard authenticated snapshot: OK")

            agent_path = f"/api/v1/applications/{application_id}/agents"
            agent = expect(api.post(agent_path), 201, "Register dashboard test agent")
            agent_headers = {"Authorization": f"Bearer {agent['token']}"}
            identity = {"agent_id": agent["agent_id"], "application_id": application_id}
            event_id = str(uuid4())
            try:
                expect(api.post("/api/v1/agents/heartbeat", headers=agent_headers, json={
                    **identity, "status": "healthy", "timestamp": datetime.now(timezone.utc).isoformat(),
                }), 200, "Send live heartbeat")
                expect(api.post("/api/v1/telemetry", headers=agent_headers, json={
                    **identity, "event_id": event_id, "timestamp": datetime.now(timezone.utc).isoformat(),
                    "level": "INFO", "source": "dashboard-websocket-test", "message": "Synthetic live dashboard event",
                }), 201, "Send live telemetry")

                seen_agent = seen_log = False
                deadline = time.monotonic() + 45
                while not (seen_agent and seen_log) and time.monotonic() < deadline:
                    try:
                        event = json.loads(socket.recv(timeout=max(0.1, deadline - time.monotonic())))
                    except TimeoutError:
                        break
                    if event.get("application_id") != application_id:
                        raise SystemExit("Dashboard event used the wrong application.")
                    data = event["data"]
                    if event["type"] == "agent.status_changed" and data["agent_id"] == agent["agent_id"] and data["connection_status"] == "online":
                        seen_agent = True
                    if event["type"] == "log.created" and data["event_id"] == event_id:
                        seen_log = True
                if not seen_agent or not seen_log:
                    raise SystemExit("Expected agent status and log events were not both received.")
                print("Live agent status: OK")
                print("Live telemetry event: OK")
            finally:
                expect(api.post(f"{agent_path}/{agent['agent_id']}/revoke"), 200, "Revoke test agent")

        with connect(url, open_timeout=15) as socket:
            invalid = {"type": "dashboard.hello", "data": {"application_id": str(uuid4()), "access_token": session.access_token}}
            socket.send(json.dumps(invalid))
            response = json.loads(socket.recv(timeout=30))
            if response["type"] != "dashboard.error" or response["data"]["code"] != "unauthorized":
                raise SystemExit("An unauthorized application was not rejected.")
            print("Application ownership isolation: OK")
    print("Dashboard WebSocket API: PASS")


if __name__ == "__main__":
    main()
