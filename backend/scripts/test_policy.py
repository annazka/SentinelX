"""Validate and approve or reject a proposed sandbox mitigation."""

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
        incident_id = str(UUID(input("Analyzed sandbox incident ID: ").strip()))
    except ValueError:
        raise SystemExit("Enter a valid incident UUID.") from None

    try:
        session = create_client(url, key).auth.sign_in_with_password({"email": email, "password": password}).session
    except AuthError:
        raise SystemExit("Login failed. Check the email and password.") from None
    if session is None:
        raise SystemExit("Supabase did not return a user session.")

    headers = {"Authorization": f"Bearer {session.access_token}"}
    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=30.0, headers=headers) as api:
        actions = expect(api.get(f"/api/v1/incidents/{incident_id}/actions"), 200, "List proposed actions")
        if not actions:
            raise SystemExit("The incident has no mitigation proposal. Analyze an incident first.")
        action = actions[0]
        action_path = f"/api/v1/actions/{action['action_id']}"
        print(f"Action: {action['action_type']}; risk: {action['risk']}; status: {action['status']}")

        validated = expect(api.post(f"{action_path}/validate"), 200, "Validate policy")
        print(f"Policy reason: {validated['policy_reason']}")
        if validated["status"] == "awaiting_approval":
            if not validated["requires_approval"]:
                raise SystemExit("Action must require approval.")
            decision = input("Decision [approve/reject]: ").strip().lower()
            if decision not in ("approve", "reject"):
                raise SystemExit("Enter approve or reject to complete the test. The action is still awaiting approval.")
            reason = input("Optional decision reason: ").strip() or None
        elif validated["status"] in ("approved", "rejected"):
            previous = api.get(f"{action_path}/approval")
            if previous.status_code != 200:
                raise SystemExit("Policy rejected the action; no human approval is available.")
            approval_record = previous.json()
            decision = "approve" if approval_record["decision"] == "approved" else "reject"
            reason = approval_record.get("reason")
            print(f"Existing decision: {decision}")
        else:
            raise SystemExit(f"Action is unavailable for an approval test: {validated['status']}")

        updated = expect(api.post(f"{action_path}/{decision}", json={"reason": reason}), 200, "Submit approval decision")
        expected_status = "approved" if decision == "approve" else "rejected"
        if updated["status"] != expected_status:
            raise SystemExit("Action status does not match the submitted decision.")

        approval = expect(api.get(f"{action_path}/approval"), 200, "Read persisted decision")
        if approval["decision"] != expected_status:
            raise SystemExit("Persisted approval does not match the submitted decision.")

        expect(api.post(f"{action_path}/{decision}", json={"reason": reason}), 200, "Replay same decision")
        opposite = "reject" if decision == "approve" else "approve"
        expect(api.post(f"{action_path}/{opposite}", json={"reason": "Conflicting decision test"}), 409, "Reject conflicting decision")
        incident = expect(api.get(f"/api/v1/incidents/{incident_id}"), 200, "Read incident status")
        expected_incident = "mitigating" if decision == "approve" else "escalated"
        if incident["status"] != expected_incident:
            raise SystemExit("Incident status was not updated correctly.")
        print(f"Incident status: {incident['status']}")
        print("Policy and approval API: PASS")


if __name__ == "__main__":
    main()
