"""Target-specific mitigation and independent HTTP probes for a real application."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit

import httpx

from .config import Settings


def local_path(value: Any) -> str:
    if not isinstance(value, str) or not value.startswith("/") or value.startswith("//") or "\\" in value:
        raise ValueError("Integration endpoints must be paths on the configured application")
    parsed = urlsplit(value)
    if parsed.scheme or parsed.netloc or parsed.fragment or any(part in {".", ".."} for part in parsed.path.split("/")):
        raise ValueError("Invalid integration endpoint path")
    return value


class ApplicationIntegration:
    def __init__(self, settings: Settings, allowed_actions: set[str], transport: httpx.BaseTransport | None = None):
        config = json.loads(settings.application_integration.read_text(encoding="utf-8"))
        self.fingerprint = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()
        if config.get("application_id") != settings.application_id:
            raise ValueError("Application integration does not match the registered application")
        url = urlsplit(config["base_url"])
        if not url.hostname or url.username or url.password or url.query or url.fragment or url.path not in {"", "/"}:
            raise ValueError("Application base URL must be an HTTP origin")
        if url.scheme != "https" and (url.scheme != "http" or url.hostname not in {"127.0.0.1", "localhost", "::1"}):
            raise ValueError("Use HTTPS for a remote application")
        if len(settings.application_control_token) < 32:
            raise ValueError("Application control token must be at least 32 characters")
        self.actions = config["actions"]
        if not isinstance(self.actions, dict) or not self.actions or not self.actions.keys() <= allowed_actions:
            raise ValueError("Integration specifies an unsupported action")
        for action in self.actions.values():
            apply_path = local_path(action["apply_path"])
            rollback_path = local_path(action["rollback_path"])
            probes = action["checks"]
            if apply_path == rollback_path or not isinstance(probes, list) or not 2 <= len(probes) <= 6:
                raise ValueError("Each action requires distinct mutation endpoints and two to six probes")
            if {probe["category"] for probe in probes} != {"functionality", "security"}:
                raise ValueError("Both functional and security probes are required")
            for probe in probes:
                path = local_path(probe["path"])
                if path in {apply_path, rollback_path} or probe.get("method", "GET") not in {"GET", "POST"}:
                    raise ValueError("Verification must use independent GET or POST endpoints")
                if not isinstance(probe.get("name"), str) or not 1 <= len(probe["name"]) <= 200:
                    raise ValueError("Verification probe requires a name")
                status = probe["expected_status"]
                expected_containment = (status == 503 and probe["category"] == "security" and bool(probe.get("expected_json")))
                if type(status) is not int or (not expected_containment and (not 200 <= status < 500 or 300 <= status < 400)):
                    raise ValueError("Verification requires an explicit successful or expected denial status")
                if not isinstance(probe.get("expected_json", {}), dict):
                    raise ValueError("Expected JSON must be an object of field/value assertions")
                if type(probe.get("authenticated", False)) is not bool or (probe.get("authenticated") and not settings.application_probe_token):
                    raise ValueError("Authenticated probes require a separate application probe token")
                forbidden = probe.get("forbidden_text", [])
                if not isinstance(forbidden, list) or any(not isinstance(value, str) or not value for value in forbidden):
                    raise ValueError("Forbidden text must contain nonempty strings")
        self.settings = settings
        self.client = httpx.Client(base_url=config["base_url"], timeout=settings.action_timeout,
                                   follow_redirects=False, trust_env=False, transport=transport)

    def close(self) -> None:
        self.client.close()

    def _mutation(self, endpoint: str, action_id: str, expected: str, timeout: float) -> None:
        response = self.client.post(endpoint, headers={"Authorization": f"Bearer {self.settings.application_control_token}"},
                                    json={"action_id": action_id, "application_id": self.settings.application_id,
                                          "agent_id": self.settings.agent_id}, timeout=timeout)
        response.raise_for_status()
        result = response.json()
        if not isinstance(result, dict) or result.get("action_id") != action_id or result.get(expected) is not True:
            raise ValueError("Application did not confirm the requested state change")

    def rollback(self, action_type: str, action_id: str) -> list[str]:
        try:
            self._mutation(self.actions[action_type]["rollback_path"], action_id, "rolled_back", self.settings.action_timeout)
            return ["Application confirmed rollback for this action ID."]
        except (httpx.HTTPError, ValueError, KeyError):
            return ["Application rollback could not be confirmed; manual escalation is required."]

    def execute(self, action_type: str, action_id: str, deadline: str) -> dict[str, Any]:
        config = self.actions.get(action_type)
        if config is None:
            return {"result": {"status": "rejected", "evidence": ["This action is not configured for the application."]},
                    "verification": {"passed": False, "checks": []}}
        expires = datetime.fromisoformat(deadline.replace("Z", "+00:00"))
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)

        def remaining() -> float:
            seconds = (expires - datetime.now(timezone.utc)).total_seconds()
            # Reserve time for rollback and reporting before the backend deadline.
            available = seconds - self.settings.action_timeout - 10
            if available <= 0:
                raise httpx.TimeoutException("Insufficient action deadline remaining")
            return min(self.settings.action_timeout, available)

        evidence = []
        checks = []
        try:
            timeout = remaining()
        except httpx.TimeoutException:
            return {"result": {"status": "timed_out", "evidence": ["Insufficient time to execute and verify safely."]},
                    "verification": {"passed": False, "checks": []}}
        try:
            self._mutation(config["apply_path"], action_id, "applied", timeout)
        except (httpx.HTTPError, ValueError):
            evidence = ["Application action could not be confirmed.", *self.rollback(action_type, action_id)]
            return {"result": {"status": "failed", "evidence": evidence}, "verification": {"passed": False, "checks": []}}

        evidence.append("Application confirmed the approved action.")
        for probe in config["checks"]:
            passed = False
            detail = "Probe could not be completed."
            try:
                method = probe.get("method", "GET")
                kwargs = {"json": probe["body"]} if method == "POST" and "body" in probe else {}
                if probe.get("authenticated"):
                    kwargs["headers"] = {"Authorization": f"Bearer {self.settings.application_probe_token}"}
                response = self.client.request(method, probe["path"], timeout=remaining(), **kwargs)
                passed = response.status_code == probe["expected_status"]
                expected_json = probe.get("expected_json", {})
                if expected_json:
                    body = response.json()
                    passed = passed and isinstance(body, dict) and all(
                        key in body and type(body[key]) is type(value) and body[key] == value for key, value in expected_json.items()
                    )
                passed = passed and all(value not in response.text for value in probe.get("forbidden_text", []))
                detail = f"HTTP {response.status_code}; configured assertions {'passed' if passed else 'failed'}."
            except (httpx.HTTPError, ValueError):
                passed = False
            checks.append({"name": probe["name"], "category": probe["category"], "passed": passed, "evidence": detail})
        passed = all(check["passed"] for check in checks)
        if passed and (self.settings.emergency_stop_file.exists() or expires <= datetime.now(timezone.utc)):
            checks.append({"name": "execution_safety", "category": "security", "passed": False,
                           "evidence": "Emergency stop or execution deadline triggered before verification completed."})
            passed = False
        if not passed:
            evidence.extend(self.rollback(action_type, action_id))
        return {"result": {"status": "succeeded", "evidence": evidence}, "verification": {"passed": passed, "checks": checks}}
