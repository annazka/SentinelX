"""Exercise the authenticated applications API against the configured project."""

from getpass import getpass
from pathlib import Path

import httpx
from dotenv import dotenv_values
from supabase import create_client
from supabase_auth.errors import AuthError


def main() -> None:
    config = dotenv_values(Path(__file__).resolve().parents[1] / ".env")
    url = config.get("SUPABASE_URL")
    publishable_key = config.get("SUPABASE_PUBLISHABLE_KEY")
    if not url or not publishable_key:
        raise SystemExit("Configure the Supabase URL and publishable key in backend/.env.")

    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=15.0) as api:
        try:
            health = api.get("/health")
            health.raise_for_status()
        except httpx.HTTPError:
            raise SystemExit("Start the FastAPI backend before running this check.") from None

        email = input("Supabase test user email: ").strip()
        password = getpass("Supabase test user password: ")
        name = input("Application name [SentinelX Sandbox]: ").strip() or "SentinelX Sandbox"

        auth = create_client(url, publishable_key)
        try:
            session = auth.auth.sign_in_with_password({"email": email, "password": password}).session
        except AuthError:
            raise SystemExit("Login failed. Check the email, password, and email confirmation.") from None
        if session is None:
            raise SystemExit("Supabase did not return a user session.")

        api.headers["Authorization"] = f"Bearer {session.access_token}"
        existing = api.get("/api/v1/applications")
        if existing.status_code != 200:
            raise SystemExit(f"List applications failed (HTTP {existing.status_code}).")
        print("Authenticated list: OK")

        created = api.post("/api/v1/applications", json={"name": name})
        if created.status_code != 201:
            raise SystemExit(f"Create application failed (HTTP {created.status_code}).")
        application_id = created.json()["application_id"]
        print(f"Create application: OK ({application_id})")

        listed = api.get("/api/v1/applications")
        if listed.status_code != 200 or not any(
            item["application_id"] == application_id for item in listed.json()
        ):
            raise SystemExit("Application was created but could not be found in the list.")
        print("Authenticated application API: PASS")


if __name__ == "__main__":
    main()
