from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse
from uuid import UUID

from dotenv import load_dotenv


@dataclass(frozen=True)
class HealthCheck:
    name: str
    url: str
    source: str
    timeout_seconds: float = 3.0


@dataclass(frozen=True)
class Settings:
    backend_url: str
    application_id: str
    agent_id: str
    agent_token: str
    heartbeat_interval: float
    telemetry_interval: float
    action_poll_interval: float
    request_timeout: float
    log_files: tuple[Path, ...]
    health_checks: tuple[HealthCheck, ...]
    metrics_enabled: bool
    cpu_warning_percent: float
    memory_warning_percent: float
    sandbox_control_url: str
    sandbox_control_token: str
    emergency_stop_file: Path
    action_timeout: float
    state_path: Path
    application_integration: Path | None = None
    application_control_token: str = ""
    application_probe_token: str = ""
    log_sources: tuple[tuple[Path, str], ...] = ()


def _positive_float(name: str, default: float) -> float:
    raw = os.getenv(name, str(default))
    try:
        value = float(raw)
    except ValueError as error:
        raise ValueError(f"{name} must be a number") from error
    if value <= 0:
        raise ValueError(f"{name} must be greater than zero")
    return value


def load_settings(env_file: str | Path | None = None) -> Settings:
    if env_file is None:
        env_file = Path.cwd() / ".env"
    load_dotenv(env_file, override=False)

    backend_url = os.getenv("SENTINELX_BACKEND_URL", "").rstrip("/")
    application_id = os.getenv("SENTINELX_APPLICATION_ID", "").strip()
    agent_id = os.getenv("SENTINELX_AGENT_ID", "").strip()
    agent_token = os.getenv("SENTINELX_AGENT_TOKEN", "").strip()
    if not all((backend_url, application_id, agent_id, agent_token)):
        raise ValueError("Set backend URL, application ID, agent ID, and agent token in .env")

    parsed = urlparse(backend_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("SENTINELX_BACKEND_URL must be an absolute HTTP(S) URL")
    if parsed.username or parsed.password:
        raise ValueError("Do not put credentials in SENTINELX_BACKEND_URL")
    if parsed.scheme != "https" and parsed.hostname not in {"localhost", "127.0.0.1", "::1", "host.docker.internal", "sentinelx-backend"}:
        raise ValueError("Use HTTPS for a non-local backend URL")
    if len(agent_token) < 32 or len(agent_token) > 128 or not agent_token.startswith("sx_"):
        raise ValueError("SENTINELX_AGENT_TOKEN has an invalid format")
    try:
        application_id = str(UUID(application_id))
        agent_id = str(UUID(agent_id))
    except ValueError as error:
        raise ValueError("Application ID and Agent ID must be UUIDs") from error

    raw_checks = os.getenv("SENTINELX_HEALTH_CHECKS_JSON", "[]")
    try:
        check_rows = json.loads(raw_checks)
        checks = tuple(
            HealthCheck(
                name=str(row["name"]),
                url=str(row["url"]),
                source=str(row["source"]),
                timeout_seconds=float(row.get("timeout_seconds", 3)),
            )
            for row in check_rows
        )
    except (ValueError, TypeError, KeyError) as error:
        raise ValueError("SENTINELX_HEALTH_CHECKS_JSON must be a JSON array of health checks") from error
    for check in checks:
        target = urlparse(check.url)
        if target.scheme not in {"http", "https"} or not target.netloc:
            raise ValueError(f"Health check {check.name!r} must use an absolute HTTP(S) URL")
        if check.timeout_seconds <= 0:
            raise ValueError(f"Health check {check.name!r} timeout must be greater than zero")
        if not check.name or not check.source or len(check.source) > 200:
            raise ValueError("Health check name and source are required; source must be at most 200 chars")

    raw_files = os.getenv("SENTINELX_LOG_FILES", "")
    log_files = tuple(Path(item.strip()).expanduser() for item in raw_files.split(",") if item.strip())
    raw_sources = json.loads(os.getenv("SENTINELX_LOG_SOURCES_JSON", "{}"))
    if not isinstance(raw_sources, dict) or any(
        not isinstance(source, str) or not source.strip() or len(source) > 200
        for source in raw_sources.values()
    ):
        raise ValueError("SENTINELX_LOG_SOURCES_JSON must map file paths to source names")
    log_sources = tuple((Path(path).expanduser(), source) for path, source in raw_sources.items())
    log_files = tuple(dict.fromkeys((*log_files, *(path for path, _ in log_sources))))
    cpu_limit = float(os.getenv("SENTINELX_CPU_WARNING_PERCENT", "90"))
    memory_limit = float(os.getenv("SENTINELX_MEMORY_WARNING_PERCENT", "90"))
    if not 0 < cpu_limit <= 100 or not 0 < memory_limit <= 100:
        raise ValueError("CPU and memory warning thresholds must be between 0 and 100")
    sandbox_url = os.getenv("SENTINELX_SANDBOX_CONTROL_URL", "").rstrip("/")
    sandbox_token = os.getenv("SENTINELX_SANDBOX_CONTROL_TOKEN", "").strip()
    integration_path = os.getenv("SENTINELX_APPLICATION_INTEGRATION", "").strip()
    application_token = os.getenv("SENTINELX_APPLICATION_CONTROL_TOKEN", "").strip()
    if bool(integration_path) != bool(application_token):
        raise ValueError("Set both application integration file and application control token")
    if integration_path and (sandbox_url or sandbox_token):
        raise ValueError("Configure either a real application or a sandbox for this agent")
    if bool(sandbox_url) != bool(sandbox_token):
        raise ValueError("Set both sandbox control URL and token, or leave both unset")
    if sandbox_token and len(sandbox_token) < 32:
        raise ValueError("Sandbox control token must be at least 32 characters")
    if sandbox_url:
        sandbox_parsed = urlparse(sandbox_url)
        if sandbox_parsed.scheme not in {"http", "https"} or not sandbox_parsed.netloc:
            raise ValueError("SENTINELX_SANDBOX_CONTROL_URL must be an absolute HTTP(S) URL")
        if sandbox_parsed.username or sandbox_parsed.password:
            raise ValueError("Do not put credentials in SENTINELX_SANDBOX_CONTROL_URL")
        if sandbox_parsed.scheme != "https" and sandbox_parsed.hostname not in {"localhost", "127.0.0.1", "::1", "sandbox", "sentinelx-sandbox"}:
            raise ValueError("Use HTTPS for a non-local sandbox control URL")

    return Settings(
        backend_url=backend_url,
        application_id=application_id,
        agent_id=agent_id,
        agent_token=agent_token,
        heartbeat_interval=_positive_float("SENTINELX_HEARTBEAT_INTERVAL_SECONDS", 30),
        telemetry_interval=_positive_float("SENTINELX_TELEMETRY_INTERVAL_SECONDS", 15),
        action_poll_interval=_positive_float("SENTINELX_ACTION_POLL_INTERVAL_SECONDS", 5),
        request_timeout=_positive_float("SENTINELX_REQUEST_TIMEOUT_SECONDS", 5),
        log_files=log_files,
        health_checks=checks,
        metrics_enabled=os.getenv("SENTINELX_METRICS_ENABLED", "true").lower() in {"1", "true", "yes"},
        cpu_warning_percent=cpu_limit,
        memory_warning_percent=memory_limit,
        sandbox_control_url=sandbox_url,
        sandbox_control_token=sandbox_token,
        emergency_stop_file=Path(os.getenv("SENTINELX_EMERGENCY_STOP_FILE", "./.sentinelx-stop")).expanduser(),
        action_timeout=_positive_float("SENTINELX_ACTION_TIMEOUT_SECONDS", 20),
        state_path=Path(os.getenv("SENTINELX_AGENT_STATE_PATH", "./.sentinelx-agent.sqlite")).expanduser(),
        application_integration=Path(integration_path).expanduser() if integration_path else None,
        application_control_token=application_token,
        application_probe_token=os.getenv("SENTINELX_APPLICATION_PROBE_TOKEN", "").strip(),
        log_sources=log_sources,
    )

