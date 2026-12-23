"""Run a sandbox failure through the real local collector and executor."""

import time
from getpass import getpass
from pathlib import Path

import httpx
from dotenv import dotenv_values
from supabase import create_client
from supabase_auth.errors import AuthError


SCENARIOS = {
    "1": ("authentication_failure", "enable_fail_closed"),
    "2": ("database_failure", "enter_database_limited_mode"),
    "3": ("external_api_failure", "open_circuit_breaker"),
    "4": ("resource_exhaustion", "apply_resource_limits"),
    "5": ("sensitive_error_exposure", "enable_safe_error_handler"),
    "6": ("transaction_corruption", "rollback_failed_transaction"),
    "7": ("race_condition", "enforce_idempotency_guard"),
    "8": ("unhandled_exception", "enable_exception_validation"),
}


def expect(response, operation, expected=200):
    if response.status_code != expected:
        raise SystemExit(f"{operation} failed (HTTP {response.status_code}).")
    return response.json()


def find_incidents(api, application_id):
    return expect(api.get("/api/v1/incidents", params={"application_id": application_id, "limit": 200}), "List incidents")


def get_analysis(api, path):
    current = api.get(f"{path}/analysis")
    if current.status_code == 404:
        return None
    return expect(current, "Read current analysis")


def analyze_or_resume(api, path):
    analysis = get_analysis(api, path)
    if analysis and analysis["status"] == "succeeded":
        print("Using the completed Gemini analysis.")
        return analysis

    if not analysis or analysis["status"] == "failed":
        print("Waiting for Gemini analysis...")
        try:
            response = api.post(f"{path}/analyze", timeout=240.0)
        except httpx.TimeoutException:
            print("Analysis request is still pending; checking its stored status...")
        else:
            if response.status_code != 409:
                return expect(response, "AI analysis")

    deadline = time.monotonic() + 600
    while time.monotonic() < deadline:
        current = get_analysis(api, path)
        if current and current["status"] == "succeeded":
            return current
        if current and current["status"] == "failed":
            raise SystemExit("Gemini analysis failed. Run this script again to retry the same incident.")
        if current is None:
            raise SystemExit("Analysis has not started. Run this script again to retry the same incident.")
        time.sleep(5)
    raise SystemExit("Analysis is still running. Run this script again to resume the same incident.")


def detect_or_resume(api, application_id, agent_id, scenario, sandbox_path, sandbox_url):
    status = expect(api.get(f"{sandbox_path}/status"), "Read sandbox status")
    initial = find_incidents(api, application_id)
    existing = [item for item in initial if item["agent_id"] == agent_id and item["scenario"] == scenario and item["status"] != "resolved"]
    if existing:
        incident = existing[0]
        if incident["status"] == "escalated":
            raise SystemExit(f"Incident {incident['incident_id']} is escalated and needs review before another test.")
        if incident["status"] in ("detected", "investigating", "awaiting_approval") and not status["scenarios"][scenario]["failing"]:
            raise SystemExit(f"Incident {incident['incident_id']} is still open but the sandbox has been reset. Review it before continuing.")
        print(f"Resuming existing incident: {incident['incident_id']} ({incident['status']})")
        return incident

    expect(api.post(f"{sandbox_path}/reset", json={"scenario": scenario}), "Reset scenario")
    expect(api.post(f"{sandbox_path}/trigger", json={"scenario": scenario}), "Trigger failure")
    failed = expect(api.get(f"{sandbox_path}/status"), "Read failed sandbox")
    if not failed["scenarios"][scenario]["failing"] or httpx.get(f"{sandbox_url}/health/{scenario}", timeout=5).status_code != 503:
        raise SystemExit("Sandbox did not enter its failure state.")
    print(f"Sandbox trigger: OK ({scenario} health HTTP 503)")

    known_ids = {incident["incident_id"] for incident in initial}
    deadline = time.monotonic() + 100
    print("Waiting for the local agent to send three failure observations...")
    while time.monotonic() < deadline:
        for incident in find_incidents(api, application_id):
            if incident["incident_id"] not in known_ids and incident["agent_id"] == agent_id and incident["scenario"] == scenario:
                print(f"Incident detected from real agent: OK ({incident['incident_id']})")
                return incident
        time.sleep(4)
    raise SystemExit("No new incident detected from the local agent within 100 seconds.")


def main():
    root = Path(__file__).resolve().parents[2]
    backend = dotenv_values(root / "backend" / ".env")
    agent = dotenv_values(root / "agent" / ".env")
    application_id = agent.get("SENTINELX_APPLICATION_ID")
    agent_id = agent.get("SENTINELX_AGENT_ID")
    backend_url = agent.get("SENTINELX_BACKEND_URL")
    sandbox_url = agent.get("SENTINELX_SANDBOX_CONTROL_URL")
    if not all((application_id, agent_id, backend_url, sandbox_url)):
        raise SystemExit("Provision and start the local agent first.")

    email = input("Supabase test user email: ").strip()
    password = getpass("Supabase test user password: ")
    try:
        session = create_client(backend["SUPABASE_URL"], backend["SUPABASE_PUBLISHABLE_KEY"]).auth.sign_in_with_password({
            "email": email, "password": password,
        }).session
    except AuthError:
        raise SystemExit("Login failed. Check the email and password.") from None
    if session is None:
        raise SystemExit("Supabase did not return a session.")

    print("1. Authentication failure")
    print("2. Database failure")
    print("3. External API failure")
    print("4. Resource exhaustion")
    print("5. Sensitive error exposure")
    print("6. Transaction corruption")
    print("7. Race condition")
    print("8. Unhandled exception / missing parameter")
    selection = input("Scenario [1]: ").strip() or "1"
    if selection not in SCENARIOS:
        raise SystemExit("Select a scenario from 1 to 8.")
    scenario, expected_action = SCENARIOS[selection]

    headers = {"Authorization": f"Bearer {session.access_token}"}
    with httpx.Client(base_url=backend_url, headers=headers, timeout=30.0) as api:
        agents = expect(api.get(f"/api/v1/applications/{application_id}/agents"), "Read agents")
        if not any(item["agent_id"] == agent_id and item["connection_status"] == "online" for item in agents):
            raise SystemExit("The configured local agent is offline. Keep its monitoring process running.")
        print("Live local agent: ONLINE")

        sandbox_path = f"/api/v1/applications/{application_id}/sandbox"
        detected = detect_or_resume(api, application_id, agent_id, scenario, sandbox_path, sandbox_url)
        incident_id = detected["incident_id"]
        path = f"/api/v1/incidents/{incident_id}"

        analysis = analyze_or_resume(api, path)
        if analysis["status"] != "succeeded" or analysis["analysis"] is None:
            raise SystemExit("Analysis did not produce a saved result.")
        plan = analysis["analysis"]["plan"]
        if plan is None or plan["action_type"] != expected_action:
            raise SystemExit("AI did not produce the expected safe sandbox action. Review the incident analysis.")
        print(f"AI proposal: OK ({expected_action})")

        actions = expect(api.get(f"{path}/actions"), "Read proposed action")
        if not actions:
            raise SystemExit("The incident has no mitigation action.")
        action_id = actions[0]["action_id"]
        action_path = f"/api/v1/actions/{action_id}"
        validated = expect(api.post(f"{action_path}/validate"), "Validate policy")
        if validated["status"] == "awaiting_approval":
            print("Policy validation: OK")
            if input("Type approve to authorize mitigation in the local sandbox: ").strip().lower() != "approve":
                raise SystemExit("Action remains awaiting approval.")
            expect(api.post(f"{action_path}/approve", json={"reason": "Local agent sandbox integration test"}), "Approve action")
            print("Approval: OK; waiting for Ahmad's local executor...")
        elif validated["status"] in ("approved", "executing", "succeeded"):
            print("Approval already recorded; waiting for Ahmad's local executor...")
        else:
            raise SystemExit("The action did not pass policy validation.")

        deadline = time.monotonic() + 180
        previous_status = None
        while time.monotonic() < deadline:
            incident = expect(api.get(path), "Read incident status")
            if incident["status"] != previous_status:
                print(f"Incident status: {incident['status']}")
                previous_status = incident["status"]
            if previous_status in ("resolved", "escalated"):
                break
            time.sleep(3)
        if previous_status != "resolved":
            raise SystemExit(f"Incident did not resolve (status: {previous_status}). Inspect {path}/report.")

        report = expect(api.get(f"{path}/report"), "Read incident report")
        verification = next((item for item in report["verification_results"] if item["action_id"] == action_id), None)
        sandbox = expect(api.get(f"{sandbox_path}/status"), "Read mitigated sandbox")
        if not verification or not verification["passed"] or not sandbox["scenarios"][scenario]["mitigated"]:
            raise SystemExit("Verification or sandbox mitigation was not confirmed.")
        if httpx.get(f"{sandbox_url}/health/{scenario}", timeout=5).status_code != 200:
            raise SystemExit("Sandbox health endpoint did not recover to HTTP 200.")
        print("Agent executor and verification: OK")
        for check in verification["checks"]:
            print(f"{check['category']}: {check['evidence']}")
        print("Sandbox health recovered: HTTP 200")
        print(f"Detection seconds: {report['metrics']['detection_seconds']}")
        print(f"Recovery seconds: {report['metrics']['recovery_seconds']}")
        print(f"Incident ID: {incident_id}")
        print("Real local agent sandbox integration: PASS")


if __name__ == "__main__":
    main()
