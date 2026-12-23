from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from .api import AgentAPI, AgentAPIError
from .application import ApplicationIntegration
from .config import Settings
from .redaction import redact


ALLOWED_ACTIONS = {
    "authentication_failure": "enable_fail_closed",
    "database_failure": "enter_database_limited_mode",
    "external_api_failure": "open_circuit_breaker",
    "resource_exhaustion": "apply_resource_limits",
    "sensitive_error_exposure": "enable_safe_error_handler",
    "transaction_corruption": "rollback_failed_transaction",
    "race_condition": "enforce_idempotency_guard",
    "unhandled_exception": "enable_exception_validation",
}


class ActionStore:
    """Persist action results so a repeated backend claim never re-runs a mitigation."""

    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(path)
        self.connection.execute(
            "create table if not exists action_runs (action_id text primary key, payload text not null)"
        )
        self.connection.commit()

    def get(self, action_id: str) -> dict[str, Any] | None:
        row = self.connection.execute("select payload from action_runs where action_id = ?", (action_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def put_if_absent(self, action_id: str, payload: dict[str, Any]) -> bool:
        cursor = self.connection.execute(
            "insert or ignore into action_runs (action_id, payload) values (?, ?)",
            (action_id, json.dumps(payload)),
        )
        self.connection.commit()
        return cursor.rowcount == 1

    def update(self, action_id: str, payload: dict[str, Any]) -> None:
        self.connection.execute("update action_runs set payload = ? where action_id = ?", (json.dumps(payload), action_id))
        self.connection.commit()

    def pending(self) -> list[tuple[str, dict[str, Any]]]:
        rows = self.connection.execute("select action_id, payload from action_runs").fetchall()
        return [(action_id, payload) for action_id, raw in rows
                if (payload := json.loads(raw)).get("delivery_pending") is True]

    def reserved(self) -> list[tuple[str, dict[str, Any]]]:
        rows = self.connection.execute("select action_id, payload from action_runs").fetchall()
        return [(action_id, payload) for action_id, raw in rows
                if (payload := json.loads(raw)).get("phase") == "reserved"]

    def close(self) -> None:
        self.connection.close()


class ActionExecutor:
    def __init__(self, settings: Settings, api: AgentAPI):
        if not settings.application_integration and (not settings.sandbox_control_url or not settings.sandbox_control_token):
            raise ValueError("Sandbox URL and token are required to enable action execution")
        self.settings = settings
        self.api = api
        self.application = ApplicationIntegration(settings, set(ALLOWED_ACTIONS.values())) if settings.application_integration else None
        self.store = ActionStore(settings.state_path)
        self.client = None if self.application else httpx.Client(
            base_url=settings.sandbox_control_url,
            headers={"Authorization": f"Bearer {settings.sandbox_control_token}"},
            timeout=settings.action_timeout,
        )

    def close(self) -> None:
        if self.application:
            self.application.close()
        if self.client:
            self.client.close()
        self.store.close()

    def process(self, action: dict[str, Any]) -> None:
        action_id = str(action.get("action_id", ""))
        if not action_id:
            return
        payload = self.store.get(action_id)
        if payload is None:
            reserved = {"phase": "reserved", "integration_target": self.application.fingerprint if self.application else None,
                        "application_id": action.get("application_id"), "agent_id": action.get("agent_id"),
                        "action_type": action.get("action_type"), "requires_approval": action.get("requires_approval"),
                        "status": action.get("status"), "parameters": action.get("parameters")}
            # Reserve before touching the target so a restarted agent never repeats an action ID.
            if not self.store.put_if_absent(action_id, reserved):
                payload = self.store.get(action_id)
            else:
                payload = self._prepare(action)
                payload["delivery_pending"] = True
                self.store.update(action_id, payload)
        if not payload or payload.get("phase") == "reserved":
            evidence = ["Previous execution was interrupted; action ID was not repeated."]
            if (self.application and payload and payload.get("integration_target") == self.application.fingerprint
                    and payload.get("application_id") == self.settings.application_id
                    and payload.get("agent_id") == self.settings.agent_id
                    and payload.get("action_type") == action.get("action_type")
                    and action.get("application_id") == self.settings.application_id
                    and action.get("agent_id") == self.settings.agent_id
                    and action.get("requires_approval") is True
                    and action.get("status") == "executing" and not action.get("parameters")
                    and action.get("action_type") in self.application.actions):
                evidence.extend(self.application.rollback(action["action_type"], action_id))
            payload = {
                "result": {"status": "failed", "evidence": evidence},
                "verification": {"passed": False, "checks": []},
                "delivery_pending": True,
            }
            self.store.update(action_id, payload)
        self._deliver(action_id, payload)

    def retry_pending(self) -> None:
        for action_id, payload in self.store.pending():
            try:
                self._deliver(action_id, payload)
            except AgentAPIError as error:
                if error.status != 409:
                    raise
                logging.getLogger(__name__).warning("Backend rejected stored result for action %s; manual review required", action_id)
                payload["delivery_pending"] = False
                self.store.update(action_id, payload)

    def recover_interrupted(self) -> None:
        if not self.application:
            return
        for action_id, payload in self.store.reserved():
            if (payload.get("integration_target") != self.application.fingerprint
                    or payload.get("application_id") != self.settings.application_id
                    or payload.get("agent_id") != self.settings.agent_id
                    or payload.get("requires_approval") is not True
                    or payload.get("status") != "executing" or payload.get("parameters")
                    or payload.get("action_type") not in self.application.actions):
                continue
            evidence = ["Previous application execution was interrupted.",
                        *self.application.rollback(payload["action_type"], action_id)]
            self.store.update(action_id, {"result": {"status": "failed", "evidence": evidence},
                                        "verification": {"passed": False, "checks": []}, "delivery_pending": True})

    def _deliver(self, action_id: str, payload: dict[str, Any]) -> None:
        if payload.get("delivery_pending") is False:
            return
        self.api.action_result(action_id, payload["result"]["status"], payload["result"]["evidence"])
        if payload["result"]["status"] == "succeeded":
            self.api.verification(action_id, payload["verification"]["passed"], payload["verification"]["checks"])
        payload["delivery_pending"] = False
        self.store.update(action_id, payload)

    def _prepare(self, action: dict[str, Any]) -> dict[str, Any]:
        action_id = str(action["action_id"])
        action_type = str(action.get("action_type", ""))
        params = action.get("parameters") or {}
        evidence: list[str] = []
        result_status = "failed"
        checks = [
            {"name": "sandbox_function_check", "category": "functionality", "passed": False, "evidence": "Action did not execute."},
            {"name": "sandbox_security_check", "category": "security", "passed": False, "evidence": "Action did not execute."},
        ]

        if self.settings.emergency_stop_file.exists():
            result_status = "rejected"
            evidence.append("Emergency stop is active; action was not executed.")
        elif action_type not in ALLOWED_ACTIONS.values() or params:
            result_status = "rejected"
            evidence.append("Local allowlist rejected action type, scenario, or parameters.")
        elif (
            action.get("status") != "executing"
            or action.get("application_id") != self.settings.application_id
            or action.get("agent_id") != self.settings.agent_id
            or action.get("requires_approval") is not True
        ):
            result_status = "rejected"
            evidence.append("Local identity or approval validation rejected the dispatched action.")
        elif self._expired(action.get("execution_deadline_at")):
            result_status = "timed_out"
            evidence.append("Action deadline expired before local execution.")
        elif self.application:
            return self.application.execute(action_type, action_id, action["execution_deadline_at"])
        else:
            try:
                response = self.client.post(f"/internal/actions/{action_type}", json={
                    "action_id": action_id,
                    "application_id": self.settings.application_id,
                    "agent_id": self.settings.agent_id,
                })
                response.raise_for_status()
                data = response.json()
                result_status = "succeeded"
                evidence = [redact(str(item))[:1000] for item in data.get("evidence", ["Sandbox action completed."])]
                try:
                    verification = self.client.post(f"/internal/verify/{action_type}", json={
                        "action_id": action_id,
                        "application_id": self.settings.application_id,
                        "agent_id": self.settings.agent_id,
                    })
                    verification.raise_for_status()
                    verified = verification.json()
                    returned_checks = verified.get("checks")
                    if not self._valid_checks(returned_checks) or verified.get("passed") is not True:
                        evidence.append("Independent sandbox verification did not pass.")
                        if self._valid_checks(returned_checks) and any(not check["passed"] for check in returned_checks):
                            checks = returned_checks
                    else:
                        checks = returned_checks
                except (httpx.HTTPError, ValueError) as error:
                    evidence.append(f"Independent sandbox verification failed: {type(error).__name__}.")
            except (httpx.HTTPError, ValueError) as error:
                evidence.append(f"Sandbox action failed: {type(error).__name__}.")
                evidence.extend(self._attempt_rollback(action_type, action_id))

        passed = bool(checks) and all(check.get("passed") is True for check in checks)
        if result_status == "succeeded" and not passed:
            evidence.extend(self._attempt_rollback(action_type, action_id))

        return {
            "result": {"status": result_status, "evidence": (evidence or ["No execution evidence was returned."])[:20]},
            "verification": {"passed": passed, "checks": checks[:20]},
        }

    def _attempt_rollback(self, action_type: str, action_id: str) -> list[str]:
        try:
            rollback = self.client.post(f"/internal/rollback/{action_type}", json={"action_id": action_id})
            rollback.raise_for_status()
            return [redact(str(item))[:1000] for item in rollback.json().get("evidence", ["Rollback completed."])]
        except (httpx.HTTPError, ValueError):
            return ["Rollback failed or was unavailable; manual escalation is required."]

    @staticmethod
    def _expired(value: Any) -> bool:
        if not value:
            return True
        try:
            deadline = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            if deadline.tzinfo is None:
                deadline = deadline.replace(tzinfo=timezone.utc)
            return deadline <= datetime.now(timezone.utc)
        except ValueError:
            return True

    @staticmethod
    def _valid_checks(value: Any) -> bool:
        if not isinstance(value, list) or not 1 <= len(value) <= 20:
            return False
        has_functionality = False
        has_security = False
        for check in value:
            if not isinstance(check, dict) or not isinstance(check.get("passed"), bool):
                return False
            if check.get("category") not in {"functionality", "security"}:
                return False
            if not isinstance(check.get("name"), str) or not check["name"].strip():
                return False
            if not isinstance(check.get("evidence"), str) or not check["evidence"].strip():
                return False
            has_functionality |= check["category"] == "functionality"
            has_security |= check["category"] == "security"
        return has_functionality and has_security

