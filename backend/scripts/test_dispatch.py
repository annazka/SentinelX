"""Test dispatch and verification with an explicitly simulated sandbox executor."""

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

    print("This test creates a disposable agent and synthetic incident, and simulates execution and verification.")
    user_headers = {"Authorization": f"Bearer {session.access_token}"}
    agent_path = f"/api/v1/applications/{application_id}/agents"
    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=180.0) as api:
        agent = expect(api.post(agent_path, headers=user_headers), 201, "Register dispatch test agent")
        agent_id = agent["agent_id"]
        agent_headers = {"Authorization": f"Bearer {agent['token']}"}
        identity = {"application_id": application_id, "agent_id": agent_id}
        endpoint = "/api/v1/agents/actions"

        try:
            for number in range(1, 4):
                event = {
                    **identity, "event_id": str(uuid4()), "timestamp": datetime.now(timezone.utc).isoformat(),
                    "level": "ERROR", "source": "auth", "message": "Dispatch simulation: authentication service timeout",
                }
                response = expect(api.post("/api/v1/telemetry", json=event, headers=agent_headers), 201, f"Synthetic failure {number}")
            incident_id = response.get("incident_id")
            if not incident_id:
                raise SystemExit("No incident was detected.")

            incident_path = f"/api/v1/incidents/{incident_id}"
            print("Waiting for Gemini to analyze the synthetic evidence...")
            expect(api.post(f"{incident_path}/analyze", headers=user_headers), 200, "Analyze incident")
            actions = expect(api.get(f"{incident_path}/actions", headers=user_headers), 200, "List action proposals")
            if not actions:
                raise SystemExit("The AI escalated without proposing an action.")
            action_id = actions[0]["action_id"]
            action_path = f"/api/v1/actions/{action_id}"
            validated = expect(api.post(f"{action_path}/validate", headers=user_headers), 200, "Validate policy")
            if validated["status"] != "awaiting_approval":
                raise SystemExit("The proposal was not eligible for approval.")

            expect(api.post("/api/v1/agents/heartbeat", headers=agent_headers, json={
                **identity, "timestamp": datetime.now(timezone.utc).isoformat(), "status": "healthy",
            }), 200, "Refresh agent heartbeat")
            pending = expect(api.post(f"{endpoint}/claim", json=identity, headers=agent_headers), 200, "Check dispatch before approval")
            if pending["action"] is not None:
                raise SystemExit("An unapproved action was dispatched.")

            if input("Type approve to authorize the simulated test action: ").strip().lower() != "approve":
                raise SystemExit("Test action was not approved.")
            expect(api.post(f"{action_path}/approve", json={"reason":"Simulated dispatch test only"}, headers=user_headers), 200, "Approve test action")
            expect(api.post("/api/v1/agents/heartbeat", headers=agent_headers, json={
                **identity, "timestamp": datetime.now(timezone.utc).isoformat(), "status": "healthy",
            }), 200, "Heartbeat before dispatch")
            claimed = expect(api.post(f"{endpoint}/claim", json=identity, headers=agent_headers), 200, "Claim approved action")
            if not claimed["action"] or claimed["action"]["action_id"] != action_id or claimed["action"]["status"] != "executing":
                raise SystemExit("Unexpected action dispatch.")
            replay = expect(api.post(f"{endpoint}/claim", json=identity, headers=agent_headers), 200, "Replay action claim")
            if replay["action"]["action_id"] != action_id:
                raise SystemExit("Repeated claim returned a different action.")

            result = {
                "action_id": action_id, "status": "succeeded", "timestamp": datetime.now(timezone.utc).isoformat(),
                "evidence": ["SIMULATED: sandbox executor acknowledged the fail-closed action; no service was modified."],
            }
            expect(api.post(f"{endpoint}/{action_id}/result", json=result, headers=agent_headers), 200, "Submit simulated execution result")
            expect(api.post(f"{endpoint}/{action_id}/result", json=result, headers=agent_headers), 200, "Replay execution result")
            incident = expect(api.get(incident_path, headers=user_headers), 200, "Read verifying incident")
            if incident["status"] != "verifying":
                raise SystemExit("Execution success did not move the incident to verification.")

            verification = {
                "action_id": action_id, "passed": True, "timestamp": datetime.now(timezone.utc).isoformat(),
                "checks": [
                    {"name": "simulated_function_check", "category": "functionality", "passed": True, "evidence": "SIMULATED: test fixture represents a healthy authentication service."},
                    {"name": "simulated_security_check", "category": "security", "passed": True, "evidence": "SIMULATED: test fixture represents unauthorized access being denied."},
                ],
            }
            verified = expect(api.post(f"{endpoint}/{action_id}/verification", json=verification, headers=agent_headers), 200, "Submit simulated verification")
            persisted = expect(api.get(f"{action_path}/verification", headers=user_headers), 200, "Read persisted verification")
            if not verified["passed"] or persisted["verification_id"] != verified["verification_id"]:
                raise SystemExit("Verification was not persisted correctly.")
            repeated = expect(api.post(f"{endpoint}/{action_id}/verification", json=verification, headers=agent_headers), 200, "Replay verification")
            if repeated["verification_id"] != verified["verification_id"]:
                raise SystemExit("Replay created a duplicate verification.")
            closed = expect(api.get(incident_path, headers=user_headers), 200, "Read resolved incident")
            if closed["status"] != "resolved" or not closed["resolved_at"]:
                raise SystemExit("The incident was not resolved after verification.")
        finally:
            expect(api.post(f"{agent_path}/{agent_id}/revoke", headers=user_headers), 200, "Revoke simulated test agent")

        print(f"Synthetic incident ID: {incident_id}")
        print("Action dispatch and simulated verification: PASS")


if __name__ == "__main__":
    main()
