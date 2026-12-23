"""Register a test agent and configure its local, ignored .env file."""

from getpass import getpass
from pathlib import Path

import httpx
from dotenv import dotenv_values, set_key
from supabase import create_client
from supabase_auth.errors import AuthError


def main():
    root = Path(__file__).resolve().parents[2]
    backend = dotenv_values(root / "backend" / ".env")
    agent_env = root / "agent" / ".env"
    if not agent_env.exists():
        raise SystemExit("Prepare agent/.env before provisioning the agent.")
    agent_settings = dotenv_values(agent_env)
    application_id = agent_settings.get("SENTINELX_APPLICATION_ID")
    backend_url = agent_settings.get("SENTINELX_BACKEND_URL")
    if not application_id or not backend_url:
        raise SystemExit("Configure the application ID and backend URL in agent/.env.")
    if agent_settings.get("SENTINELX_AGENT_ID") and agent_settings.get("SENTINELX_AGENT_TOKEN"):
        print("Local agent is already configured.")
        return

    with httpx.Client(base_url=backend_url, timeout=15) as api:
        try:
            api.get("/health").raise_for_status()
        except httpx.HTTPError:
            raise SystemExit("Start the SentinelX backend before registering the agent.") from None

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

        response = api.post(f"/api/v1/applications/{application_id}/agents", headers={
            "Authorization": f"Bearer {session.access_token}",
        })
        if response.status_code != 201:
            raise SystemExit(f"Agent registration failed (HTTP {response.status_code}).")

        record = response.json()
        set_key(str(agent_env), "SENTINELX_AGENT_ID", record["agent_id"])
        set_key(str(agent_env), "SENTINELX_AGENT_TOKEN", record["token"])
        print(f"Agent ID: {record['agent_id']}")
        print("Local agent configuration saved: PASS")


if __name__ == "__main__":
    main()
