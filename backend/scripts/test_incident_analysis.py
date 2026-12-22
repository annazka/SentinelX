"""Analyze an existing sandbox incident and verify its persisted result."""

from getpass import getpass
from pathlib import Path
from uuid import UUID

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
        incident_id = str(UUID(input("Detected sandbox incident ID: ").strip()))
    except ValueError:
        raise SystemExit("Enter a valid incident UUID.") from None

    try:
        session = create_client(url, key).auth.sign_in_with_password({"email": email, "password": password}).session
    except AuthError:
        raise SystemExit("Login failed. Check the email and password.") from None
    if session is None:
        raise SystemExit("Supabase did not return a user session.")

    headers = {"Authorization": f"Bearer {session.access_token}"}
    path = f"/api/v1/incidents/{incident_id}"
    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=180.0, headers=headers) as api:
        original = expect(api.get(path), 200, "Read incident")
        print(f"Analyzing {original['scenario']} with {len(original['evidence_event_ids'])} evidence events. Please wait...")
        try:
            completed = expect(api.post(f"{path}/analyze"), 200, "Run AI analysis")
        except httpx.TimeoutException:
            raise SystemExit("The request timed out. Check GET /analysis before retrying.") from None
        if completed["status"] != "succeeded" or completed["analysis"] is None:
            raise SystemExit("Analysis did not finish successfully.")

        stored = expect(api.get(f"{path}/analysis"), 200, "Read persisted analysis")
        if stored["run_id"] != completed["run_id"] or stored["analysis"] != completed["analysis"]:
            raise SystemExit("Stored analysis does not match the completed run.")

        updated = expect(api.get(path), 200, "Read updated incident")
        analysis = stored["analysis"]
        if updated["risk"] != analysis["risk"] or updated["suspected_cause"] != analysis["suspected_cause"]:
            raise SystemExit("Incident was not updated with the analysis.")
        if analysis["plan"] is not None and not analysis["plan"]["requires_approval"]:
            raise SystemExit("Mitigation proposal lacks approval requirement.")

        replay = expect(api.post(f"{path}/analyze"), 200, "Replay completed analysis")
        if replay["run_id"] != stored["run_id"]:
            raise SystemExit("Replaying the request created a second analysis run.")

        print(f"Suspected cause: {analysis['suspected_cause']}")
        print(f"Risk: {analysis['risk']}; confidence: {analysis['confidence']}")
        if analysis["plan"] is not None:
            print(f"Proposed action: {analysis['plan']['action_type']}")
        else:
            print("Recommended action: escalate")
        print(f"Run ID: {stored['run_id']}")
        print("Persisted incident AI analysis: PASS")


if __name__ == "__main__":
    main()
