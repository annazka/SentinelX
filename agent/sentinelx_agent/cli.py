"""Initialize a project, run its agent, and serve the local dashboard."""
from __future__ import annotations

import argparse
import getpass
import json
import os
import re
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from dotenv import dotenv_values

from .config import load_settings


DEFAULT_CONFIG_URL = "https://sentinelx-gules.vercel.app/api/config"
SOURCES = (
    "application", "auth", "database", "external_api", "resource_exhaustion",
    "sensitive_error_exposure", "transaction_corruption", "race_condition", "unhandled_exception",
)

AUTH_ERROR_HELP = {
    "weak_password": "Password does not meet the account password requirements. Choose a stronger password.",
    "user_already_exists": "This account already exists. Run sentinelx init without --signup.",
    "email_exists": "This email is already registered. Run sentinelx init without --signup.",
    "email_not_confirmed": "Confirm the account email before signing in.",
    "email_address_not_authorized": "The project's email provider cannot send to this address.",
    "over_email_send_rate_limit": "The project's confirmation email limit has been reached.",
    "over_request_rate_limit": "Too many authentication requests. Wait before retrying.",
    "invalid_credentials": "Check your account email and password.",
    "signup_disabled": "New account registration is disabled.",
    "validation_failed": "Check that your account email and password satisfy the registration requirements.",
    "captcha_failed": "The authentication provider requires a valid CAPTCHA response.",
}


def explain_http_error(error: httpx.HTTPStatusError) -> str:
    response = error.response
    auth_request = response.request.url.path.startswith("/auth/v1/")
    stage = "Account signup" if response.request.url.path == "/auth/v1/signup" else "Account sign-in" if auth_request else "API request"
    try:
        data = response.json()
    except ValueError:
        data = {}
    code = data.get("error_code") or data.get("code") if isinstance(data, dict) else None
    if not isinstance(code, str) or not re.fullmatch(r"[a-zA-Z0-9_]{1,80}", code):
        code = None
    help_text = AUTH_ERROR_HELP.get(code, "Check configuration and account.")
    return f"{stage} failed (HTTP {response.status_code}{f', {code}' if code else ''}). {help_text}"


def absolute_http_url(value: str) -> str:
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
        raise ValueError("Enter an absolute HTTP(S) URL without credentials or a fragment.")
    return value


def secure_origin(value: str) -> str:
    value = absolute_http_url(value).rstrip("/")
    parsed = urlsplit(value)
    if parsed.path or parsed.query or (parsed.scheme != "https" and parsed.hostname not in {"127.0.0.1", "localhost", "::1"}):
        raise ValueError("Use an HTTPS service origin, or HTTP localhost for development.")
    return value


def read_public_config(url: str) -> dict:
    absolute_http_url(url)
    if urlsplit(url).scheme != "https" and urlsplit(url).hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("The configuration URL must use HTTPS.")
    with httpx.Client(timeout=10) as client:
        response = client.get(url)
        response.raise_for_status()
        data = response.json()
    config = {key: data[key] for key in ("apiUrl", "supabaseUrl", "supabaseKey")}
    config["apiUrl"] = secure_origin(config["apiUrl"])
    config["supabaseUrl"] = secure_origin(config["supabaseUrl"])
    if not config["supabaseKey"]:
        raise ValueError("The public authentication configuration is incomplete.")
    return config


def write_private(path: Path, text: str) -> None:
    # Do not overwrite credentials from an existing initialization.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        stream.write(text)


def initialize(directory: Path, config_url: str, signup: bool) -> None:
    env = directory / ".env"
    if env.exists():
        raise ValueError(f"This project is already configured in {directory}. Run sentinelx start.")
    config = read_public_config(config_url)
    email = input("Account email: ").strip()
    password = getpass.getpass("Account password: ")
    name = input("Application name: ").strip()
    if not name or len(name) > 120:
        raise ValueError("Application name must contain 1–120 characters.")
    url = absolute_http_url(input("Website or health-check URL: ").strip())
    print("Monitoring sources:", ", ".join(SOURCES))
    source = input("Source [application]: ").strip() or "application"
    if source not in SOURCES:
        raise ValueError("Unknown monitoring source.")
    log_file = input("Optional local log file [leave blank to skip]: ").strip()
    log_path = str(Path(log_file).expanduser().resolve()) if log_file else ""
    if log_path and not Path(log_path).is_file():
        raise ValueError("The supplied log file does not exist.")

    with httpx.Client(timeout=15) as client:
        auth_path = "signup" if signup else "token?grant_type=password"
        response = client.post(
            f"{config['supabaseUrl']}/auth/v1/{auth_path}",
            headers={"apikey": config["supabaseKey"]},
            json={"email": email, "password": password},
        )
        response.raise_for_status()
        token = response.json().get("access_token")
        if not token:
            raise ValueError("Confirm your account by email, then run sentinelx init again.")
        headers = {"Authorization": f"Bearer {token}"}
        endpoint = f"{config['apiUrl']}/api/v1/applications"
        response = client.get(endpoint, headers=headers)
        response.raise_for_status()
        matches = [item for item in response.json() if item["name"] == name]
        if len(matches) > 1:
            raise ValueError("Multiple registered applications have this name. Choose a unique name.")
        if matches:
            print("Using the existing application with this name.")
            application = matches[0]
        else:
            response = client.post(endpoint, headers=headers, json={"name": name})
            response.raise_for_status()
            application = response.json()
        application_id = application["application_id"]
        response = client.post(f"{endpoint}/{application_id}/agents", headers=headers, json={})
        response.raise_for_status()
        agent = response.json()

    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    ignore = directory / ".gitignore"
    if not ignore.exists():
        write_private(ignore, "*\n")
    values = {
        "SENTINELX_BACKEND_URL": config["apiUrl"],
        "SENTINELX_APPLICATION_ID": application_id,
        "SENTINELX_AGENT_ID": agent["agent_id"],
        "SENTINELX_AGENT_TOKEN": agent["token"],
        "SENTINELX_HEALTH_CHECKS_JSON": json.dumps([{"name": "Website health", "url": url, "source": source}]),
        "SENTINELX_LOG_SOURCES_JSON": json.dumps({log_path: source} if log_path else {}),
        "SENTINELX_METRICS_ENABLED": "false",
        "SENTINELX_APPLICATION_INTEGRATION": "",
        "SENTINELX_APPLICATION_CONTROL_TOKEN": "",
        "SENTINELX_APPLICATION_PROBE_TOKEN": "",
        "SENTINELX_SANDBOX_CONTROL_URL": "",
        "SENTINELX_SANDBOX_CONTROL_TOKEN": "",
        "SENTINELX_AGENT_STATE_PATH": str(directory / "actions.sqlite"),
        "SENTINELX_EMERGENCY_STOP_FILE": str(directory / "stop"),
    }
    write_private(env, "".join(f"{key}={json.dumps(value, ensure_ascii=False)}\n" for key, value in values.items()))
    write_private(directory / "dashboard.json", json.dumps({**config, "applicationId": application_id, "source": source}))
    print("Application and agent registered. Run sentinelx start in this directory.")


def main() -> None:
    parser = argparse.ArgumentParser(prog="sentinelx", description=__doc__)
    parser.add_argument("--project", type=Path, default=Path.cwd(), help="Application directory (default: current directory)")
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="Register a real application and its local agent")
    init.add_argument("--signup", action="store_true", help="Create a SentinelX account")
    init.add_argument("--config-url", default=DEFAULT_CONFIG_URL)
    commands.add_parser("start", help="Run the agent in the foreground")
    integration = commands.add_parser("integrate", help="Configure an existing application mitigation contract")
    integration.add_argument("file", type=Path, help="Application integration JSON with real apply, rollback and verification endpoints")
    dashboard = commands.add_parser("dashboard", help="Open the dashboard on localhost")
    dashboard.add_argument("--port", type=int, default=3000)
    commands.add_parser("status", help="Check the configured backend and target endpoints")
    args = parser.parse_args()
    directory = args.project.resolve() / ".sentinelx"
    try:
        if args.command == "init":
            initialize(directory, args.config_url, args.signup)
            return
        env = directory / ".env"
        if not env.is_file():
            raise ValueError("Run sentinelx init from your application directory first.")
        for key, value in dotenv_values(env, interpolate=False).items():
            if key.startswith("SENTINELX_") and value is not None:
                os.environ[key] = value
        # The local machine may be an external HTTP monitor, not the application host.
        os.environ.setdefault("SENTINELX_METRICS_ENABLED", "false")
        settings = load_settings(env)
        if args.command == "integrate":
            from .application import ApplicationIntegration
            from .executor import ALLOWED_ACTIONS
            path = args.file.resolve()
            control = getpass.getpass("Application control token: ")
            probe = getpass.getpass("Optional verification token: ")
            configured = replace(settings, application_integration=path,
                                 application_control_token=control, application_probe_token=probe)
            adapter = ApplicationIntegration(configured, set(ALLOWED_ACTIONS.values()))
            adapter.close()
            values = dict(dotenv_values(env, interpolate=False))
            values.update(SENTINELX_APPLICATION_INTEGRATION=str(path), SENTINELX_APPLICATION_CONTROL_TOKEN=control,
                          SENTINELX_APPLICATION_PROBE_TOKEN=probe)
            temporary = env.with_suffix(".tmp")
            write_private(temporary, "".join(f"{key}={json.dumps(value or '', ensure_ascii=False)}\n" for key, value in values.items()))
            temporary.replace(env)
            print("Integration configuration validated. Test the real endpoints in staging before enabling Autopilot on the backend.")
        elif args.command == "start":
            from .main import run
            run(env)
        elif args.command == "dashboard":
            from .local_dashboard import serve
            config = json.loads((directory / "dashboard.json").read_text(encoding="utf-8"))
            serve(config, settings.backend_url, args.port)
        else:
            print(f"Application: {settings.application_id}")
            print(f"Agent: {settings.agent_id}")
            with httpx.Client(timeout=5) as client:
                health = client.get(f"{settings.backend_url}/health")
                print(f"Backend: HTTP {health.status_code}")
                for check in settings.health_checks:
                    response = client.get(check.url)
                    print(f"{check.source}: HTTP {response.status_code}")
            print("Agent heartbeat and incident status: sentinelx dashboard")
    except httpx.HTTPStatusError as error:
        parser.exit(1, explain_http_error(error) + "\n")
    except (httpx.RequestError, ValueError, OSError, KeyError) as error:
        message = str(error) if isinstance(error, ValueError) else type(error).__name__
        parser.exit(1, f"SentinelX: {message}\n")
    except KeyboardInterrupt:
        print("\nSentinelX stopped.")


if __name__ == "__main__":
    main()
