"""Send a synthetic event and verify storage, redaction, and duplicate handling."""

from datetime import datetime, timezone
from getpass import getpass
from pathlib import Path
from uuid import UUID, uuid4

import httpx
from dotenv import dotenv_values
from supabase import create_client
from supabase_auth.errors import AuthError

from test_agents import expect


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

    try:
        session = create_client(url, key).auth.sign_in_with_password({"email": email, "password": password}).session
    except AuthError:
        raise SystemExit("Login failed. Check the email and password.") from None
    if session is None:
        raise SystemExit("Supabase did not return a user session.")

    user_headers = {"Authorization": f"Bearer {session.access_token}"}
    agent_path = f"/api/v1/applications/{application_id}/agents"
    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=15.0) as api:
        agent = expect(api.post(agent_path, headers=user_headers), 201, "Register telemetry test agent")
        agent_headers = {"Authorization": f"Bearer {agent['token']}"}
        event_id = str(uuid4())
        fake_secret = "synthetic-test-value"
        event = {
            "event_id": event_id,
            "application_id": application_id,
            "agent_id": agent["agent_id"],
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": "INFO",
            "source": "telemetry-smoke-test",
            "message": f"Synthetic event; password={fake_secret}",
        }

        try:
            receipt = expect(api.post("/api/v1/telemetry", json=event, headers=agent_headers), 201, "Ingest telemetry")
            if receipt["event_id"] != event_id or not receipt["accepted"] or receipt["duplicate"]:
                raise SystemExit("Unexpected telemetry receipt.")

            duplicate = expect(api.post("/api/v1/telemetry", json=event, headers=agent_headers), 200, "Replay telemetry")
            if not duplicate["duplicate"]:
                raise SystemExit("Duplicate event was not recognized.")

            logs = expect(api.get(
                f"/api/v1/applications/{application_id}/logs",
                params={"source": event["source"], "level": event["level"]},
                headers=user_headers,
            ), 200, "Read filtered logs")
            matches = [log for log in logs if log["event_id"] == event_id]
            if len(matches) != 1 or fake_secret in matches[0]["message"] or "[REDACTED]" not in matches[0]["message"]:
                raise SystemExit("Stored log failed the redaction or deduplication check.")
            print("Redaction and deduplication: OK")
        finally:
            expect(api.post(f"{agent_path}/{agent['agent_id']}/revoke", headers=user_headers), 200, "Revoke test agent")

        expect(api.post("/api/v1/telemetry", json=event, headers=agent_headers), 401, "Reject revoked agent")
        print("Telemetry API: PASS")


if __name__ == "__main__":
    main()
