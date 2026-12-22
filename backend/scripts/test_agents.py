"""Exercise the agent token lifecycle using a disposable sandbox agent."""

from datetime import datetime, timezone
from getpass import getpass
from pathlib import Path
from uuid import UUID

import httpx
from dotenv import dotenv_values
from supabase import create_client
from supabase_auth.errors import AuthError


def expect(response: httpx.Response, expected: int, operation: str):
    if response.status_code != expected:
        raise SystemExit(f"{operation} failed (HTTP {response.status_code}).")
    print(f"{operation}: OK")
    return response.json()


def main() -> None:
    config = dotenv_values(Path(__file__).resolve().parents[1] / ".env")
    url = config.get("SUPABASE_URL")
    key = config.get("SUPABASE_PUBLISHABLE_KEY")
    if not url or not key:
        raise SystemExit("Configure the Supabase URL and publishable key in backend/.env.")

    email = input("Supabase test user email: ").strip()
    password = getpass("Supabase test user password: ")
    try:
        application_id = str(UUID(input("Sandbox application ID: ").strip()))
    except ValueError:
        raise SystemExit("Enter a valid application UUID.") from None

    auth = create_client(url, key)
    try:
        session = auth.auth.sign_in_with_password({"email": email, "password": password}).session
    except AuthError:
        raise SystemExit("Login failed. Check the email and password.") from None
    if session is None:
        raise SystemExit("Supabase did not return a user session.")

    user_headers = {"Authorization": f"Bearer {session.access_token}"}
    path = f"/api/v1/applications/{application_id}/agents"
    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=15.0) as api:
        registered = expect(api.post(path, headers=user_headers), 201, "Register agent")
        agent_id = registered["agent_id"]
        token = registered["token"]
        agent_path = f"{path}/{agent_id}"
        heartbeat_path = "/api/v1/agents/heartbeat"
        heartbeat = {
            "application_id": application_id,
            "agent_id": agent_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "status": "healthy",
        }
        original_headers = {"Authorization": f"Bearer {token}"}
        try:
            expect(api.post(heartbeat_path, json=heartbeat, headers=original_headers), 200, "Heartbeat")
            agents = expect(api.get(path, headers=user_headers), 200, "List agents")
            if not any(agent["agent_id"] == agent_id and agent["status"] == "healthy" for agent in agents):
                raise SystemExit("Heartbeat was accepted but the agent status was not found.")

            rotated = expect(api.post(f"{agent_path}/rotate", headers=user_headers), 200, "Rotate token")
            renewed_headers = {"Authorization": f"Bearer {rotated['token']}"}
            expect(api.post(heartbeat_path, json=heartbeat, headers=original_headers), 401, "Reject old token")
            expect(api.post(heartbeat_path, json=heartbeat, headers=renewed_headers), 200, "Accept renewed token")
        finally:
            expect(api.post(f"{agent_path}/revoke", headers=user_headers), 200, "Revoke test token")

        expect(api.post(heartbeat_path, json=heartbeat, headers=renewed_headers), 401, "Reject revoked token")
        print("Agent token lifecycle API: PASS")


if __name__ == "__main__":
    main()
