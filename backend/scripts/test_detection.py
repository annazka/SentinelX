"""Exercise all eight detection rules against one disposable sandbox agent."""

from datetime import datetime, timezone
from getpass import getpass
from pathlib import Path
from uuid import UUID, uuid4

import httpx
from dotenv import dotenv_values
from supabase import create_client
from supabase_auth.errors import AuthError

from test_agents import expect


SCENARIOS = (
    ("authentication_failure", "auth", "Authentication service timeout", "critical"),
    ("database_failure", "database", "Timeout acquiring connection", "high"),
    ("external_api_failure", "external_api", "Upstream API timeout: 503", "high"),
    ("resource_exhaustion", "resource_exhaustion", "Health check resource_exhaustion returned HTTP 503", "high"),
    ("sensitive_error_exposure", "sensitive_error_exposure", "Health check sensitive_error_exposure returned HTTP 503", "critical"),
    ("transaction_corruption", "transaction_corruption", "Health check transaction_corruption returned HTTP 503", "critical"),
    ("race_condition", "race_condition", "Health check race_condition returned HTTP 503", "high"),
    ("unhandled_exception", "unhandled_exception", "Health check unhandled_exception returned HTTP 503", "high"),
)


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
        agent = expect(api.post(agent_path, headers=user_headers), 201, "Register detection test agent")
        agent_headers = {"Authorization": f"Bearer {agent['token']}"}
        incident_ids = []
        try:
            for scenario, source, message, risk in SCENARIOS:
                event_ids = []
                for number in range(1, 5):
                    event = {
                        "event_id": str(uuid4()),
                        "application_id": application_id,
                        "agent_id": agent["agent_id"],
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "level": "ERROR",
                        "source": source,
                        "message": message,
                    }
                    event_ids.append(event["event_id"])
                    received = expect(api.post("/api/v1/telemetry", json=event, headers=agent_headers), 201, f"{scenario} event {number}")
                    current_id = received.get("incident_id")
                    if number < 3 and current_id is not None:
                        raise SystemExit(f"{scenario} triggered before the threshold.")
                    if number == 3:
                        if current_id is None:
                            raise SystemExit(f"{scenario} did not trigger at the threshold.")
                        incident_id = current_id
                        incident_ids.append(incident_id)
                    if number == 4 and current_id != incident_id:
                        raise SystemExit(f"{scenario} created a duplicate incident.")

                replay = expect(api.post("/api/v1/telemetry", json=event, headers=agent_headers), 200, "Replay failure event")
                if replay.get("incident_id") != incident_id or not replay["duplicate"]:
                    raise SystemExit("Failure replay did not preserve the incident identity.")

                incident = expect(api.get(f"/api/v1/incidents/{incident_id}", headers=user_headers), 200, "Read detected incident")
                if incident["scenario"] != scenario or incident["risk"] != risk or incident["status"] != "detected":
                    raise SystemExit(f"Unexpected classification for {scenario}.")
                if set(incident["evidence_event_ids"]) != set(event_ids):
                    raise SystemExit(f"Unexpected evidence for {scenario}.")
                print(f"{scenario}: PASS ({incident_id})")

            incidents = expect(api.get("/api/v1/incidents", params={"application_id": application_id}, headers=user_headers), 200, "List incidents")
            detected = {incident["incident_id"] for incident in incidents if incident["agent_id"] == agent["agent_id"]}
            if detected != set(incident_ids) or len(detected) != len(SCENARIOS):
                raise SystemExit(f"Expected exactly {len(SCENARIOS)} incidents for the test agent.")
        finally:
            expect(api.post(f"{agent_path}/{agent['agent_id']}/revoke", headers=user_headers), 200, "Revoke test agent")

        print("Rule-based incident detection: PASS")


if __name__ == "__main__":
    main()
