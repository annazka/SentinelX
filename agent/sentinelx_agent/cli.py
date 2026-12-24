"""Initialize a project, run its agent, and serve the local dashboard."""
from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import secrets
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from dotenv import dotenv_values

from .config import load_settings
from .local_session import save_session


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


def update_env(path: Path, changes: dict) -> None:
    values = dict(dotenv_values(path, interpolate=False))
    values.update(changes)
    temporary = path.with_suffix(f".{secrets.token_hex(4)}.tmp")
    write_private(temporary, "".join(f"{key}={json.dumps(value or '', ensure_ascii=False)}\n" for key, value in values.items()))
    temporary.replace(path)


def configure_gateway(project: Path, directory: Path, settings, args) -> None:
    from .gateway import ACTIONS, detect_framework, integration_contract, validate_gateway
    from .application import ApplicationIntegration
    from .executor import ALLOWED_ACTIONS

    if settings.application_integration or (directory / "gateway.json").exists():
        raise ValueError("An integration is already configured for this project. Preserve its state and active safeguards.")
    framework = args.framework or detect_framework(project)
    original = settings.health_checks[0] if settings.health_checks else None
    guessed = urlsplit(original.url) if original else None
    default_upstream = f"{guessed.scheme}://{guessed.netloc}" if guessed else ""
    upstream = secure_origin(args.upstream or input(f"Running {framework} application origin [{default_upstream}]: ").strip() or default_upstream)
    default_source = original.source if original and original.source in ACTIONS else "auth"
    source = args.source or input(f"Dependency to protect (auth/external_api) [{default_source}]: ").strip() or default_source
    health_default = guessed.path if guessed and guessed.path != "/" else "/health"
    health_path = args.health_path or input(f"Real dependency health endpoint [{health_default}]: ").strip() or health_default
    public_path = args.public_path or input("Public route that must remain available [/]: ").strip() or "/"
    protected_path = args.protected_path or input("Actual route prefix to block during a dependency failure (e.g. /api/private): ").strip()
    config = {"framework": framework, "upstream": upstream, "source": source, "health_path": health_path,
              "public_path": public_path, "protected_path": protected_path, "port": args.gateway_port}
    validate_gateway(config)
    with httpx.Client(timeout=10, follow_redirects=False) as client:
        if client.get(upstream + public_path).status_code != 200:
            raise ValueError("Start the application and choose a public route that currently returns HTTP 200.")
        if client.get(upstream + health_path).status_code not in {200, 500, 502, 503, 504}:
            raise ValueError("Choose an existing, read-only dependency health endpoint returning 200 or 5xx.")
    path = directory / "gateway-integration.json"
    control = secrets.token_urlsafe(32)
    contract = integration_contract(config, settings.application_id)
    write_private(path, json.dumps(contract, indent=2))
    configured = replace(settings, application_integration=path, application_control_token=control, application_probe_token="")
    adapter = ApplicationIntegration(configured, set(ALLOWED_ACTIONS.values()))
    adapter.close()
    write_private(directory / "gateway.json", json.dumps(config, indent=2))
    checks = [{"name": f"{framework} {source}", "url": f"http://127.0.0.1:{config['port']}/__sentinelx/health", "source": source}]
    update_env(directory / ".env", {"SENTINELX_APPLICATION_INTEGRATION": str(path),
               "SENTINELX_APPLICATION_CONTROL_TOKEN": control, "SENTINELX_APPLICATION_PROBE_TOKEN": "",
               "SENTINELX_HEALTH_CHECKS_JSON": json.dumps(checks)})
    print(f"Gateway integration configured for {framework}. Run sentinelx start while your application is running.")
    print(f"Open http://127.0.0.1:{config['port']} to use the protected application. Requests to the original port bypass the gateway.")


def change_autopilot(directory: Path, settings, enabled: bool) -> None:
    if enabled and not settings.application_integration:
        raise ValueError("Configure mitigation with sentinelx integrate before enabling Autopilot.")
    config = json.loads((directory / "dashboard.json").read_text(encoding="utf-8"))
    actions = []
    if enabled:
        from .application import ApplicationIntegration
        from .executor import ALLOWED_ACTIONS
        adapter = ApplicationIntegration(settings, set(ALLOWED_ACTIONS.values()))
        try:
            actions = list(adapter.actions)
        finally:
            adapter.close()
    email = input("Account email: ").strip()
    password = getpass.getpass("Account password: ")
    with httpx.Client(timeout=15) as client:
        auth = client.post(f"{config['supabaseUrl']}/auth/v1/token?grant_type=password",
                           headers={"apikey": config["supabaseKey"]}, json={"email": email, "password": password})
        auth.raise_for_status()
        auth_data = auth.json()
        save_session(directory / "session.json", auth_data)
        token = auth_data["access_token"]
        response = client.post(f"{settings.backend_url}/api/v1/applications/{settings.application_id}/autopilot",
                               headers={"Authorization": f"Bearer {token}"}, json={"enabled": enabled, "actions": actions})
        response.raise_for_status()
        if response.json()["autopilot"] is not enabled:
            raise ValueError("Backend did not confirm the requested Autopilot setting.")
    print(f"Autopilot {'enabled' if enabled else 'disabled'} for this application.")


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
        auth_data = response.json()
        token = auth_data.get("access_token")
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
    save_session(directory / "session.json", auth_data)
    print("Application and agent registered. Run sentinelx start in this directory.")


def main() -> None:
    parser = argparse.ArgumentParser(prog="sentinelx", description=__doc__)
    parser.add_argument("--project", type=Path, default=Path.cwd(), help="Application directory (default: current directory)")
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="Register a real application and its local agent")
    init.add_argument("--signup", action="store_true", help="Create a SentinelX account")
    init.add_argument("--config-url", default=DEFAULT_CONFIG_URL)
    commands.add_parser("start", help="Run the agent in the foreground")
    integration = commands.add_parser("integrate", help="Install the gateway SDK or configure a custom mitigation contract")
    integration.add_argument("file", type=Path, nargs="?", help="Optional custom application integration JSON")
    integration.add_argument("--framework", choices=["nextjs", "fastapi", "express", "docker"])
    integration.add_argument("--upstream", help="Running application's HTTP(S) origin")
    integration.add_argument("--source", choices=["auth", "external_api"])
    integration.add_argument("--health-path", help="Actual dependency health endpoint")
    integration.add_argument("--public-path", help="Public route that must remain available")
    integration.add_argument("--protected-path", help="Route prefix to contain if the dependency fails")
    integration.add_argument("--gateway-port", type=int, default=8088)
    autopilot = commands.add_parser("autopilot", help="Enable or disable automatic mitigation for your application")
    autopilot.add_argument("mode", choices=["on", "off"])
    commands.add_parser("restore", help="Release a gateway safeguard after the upstream recovers")
    dashboard = commands.add_parser("dashboard", help="Open the dashboard on localhost")
    dashboard.add_argument("--port", type=int, default=3000)
    commands.add_parser("login", help="Refresh the local dashboard sign-in")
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
            if args.file is None:
                configure_gateway(args.project.resolve(), directory, settings, args)
                return
            from .application import ApplicationIntegration
            from .executor import ALLOWED_ACTIONS
            path = args.file.resolve()
            control = getpass.getpass("Application control token: ")
            probe = getpass.getpass("Optional verification token: ")
            configured = replace(settings, application_integration=path,
                                 application_control_token=control, application_probe_token=probe)
            adapter = ApplicationIntegration(configured, set(ALLOWED_ACTIONS.values()))
            adapter.close()
            if (directory / "gateway.json").exists():
                raise ValueError("This project already has a gateway integration. Preserve its active safeguard state.")
            update_env(env, {"SENTINELX_APPLICATION_INTEGRATION": str(path), "SENTINELX_APPLICATION_CONTROL_TOKEN": control,
                            "SENTINELX_APPLICATION_PROBE_TOKEN": probe})
            print("Integration configuration validated. Test the real endpoints in staging before enabling Autopilot on the backend.")
        elif args.command == "start":
            from .main import run
            gateway = directory / "gateway.json"
            if gateway.exists():
                from .gateway import gateway_server
                config = json.loads(gateway.read_text(encoding="utf-8"))
                with gateway_server(config, directory / "gateway.sqlite", settings.application_control_token,
                                    settings.application_id, settings.agent_id):
                    run(env)
            else:
                run(env)
        elif args.command == "autopilot":
            change_autopilot(directory, settings, args.mode == "on")
        elif args.command == "restore":
            from .gateway import GatewayState
            gateway = directory / "gateway.json"
            if not gateway.exists():
                raise ValueError("No gateway integration is configured.")
            config = json.loads(gateway.read_text(encoding="utf-8"))
            with httpx.Client(timeout=10, follow_redirects=False) as client:
                for path in (config["health_path"], config["public_path"]):
                    if client.get(config["upstream"].rstrip("/") + path).status_code != 200:
                        raise ValueError("The dependency or public route has not recovered.")
            GatewayState(directory / "gateway.sqlite").restore()
            print("Gateway safeguard released after checking the recovered upstream.")
        elif args.command == "login":
            config = json.loads((directory / "dashboard.json").read_text(encoding="utf-8"))
            email = input("Account email: ").strip()
            password = getpass.getpass("Account password: ")
            response = httpx.post(f"{config['supabaseUrl']}/auth/v1/token?grant_type=password",
                                  headers={"apikey": config["supabaseKey"]}, json={"email": email, "password": password}, timeout=15)
            response.raise_for_status()
            save_session(directory / "session.json", response.json())
            print("Signed in. Run sentinelx dashboard.")
        elif args.command == "dashboard":
            from .local_dashboard import serve
            config = json.loads((directory / "dashboard.json").read_text(encoding="utf-8"))
            serve(config, settings.backend_url, args.port, session_path=directory / "session.json")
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
