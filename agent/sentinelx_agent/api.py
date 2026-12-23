from __future__ import annotations

import random
import time
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

import httpx

from .config import Settings
from .redaction import redact


class AgentAPIError(RuntimeError):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class AgentAPI:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None):
        self.settings = settings
        self.client = httpx.Client(
            base_url=settings.backend_url,
            headers={
                "Authorization": f"Bearer {settings.agent_token}",
                "Accept": "application/json",
                "User-Agent": "SentinelX-Local-Agent/0.1",
            },
            timeout=settings.request_timeout,
            transport=transport,
        )

    def close(self) -> None:
        self.client.close()

    def heartbeat(self, status: str = "healthy") -> dict[str, Any]:
        return self._request("POST", "/api/v1/agents/heartbeat", json={
            "application_id": self.settings.application_id,
            "agent_id": self.settings.agent_id,
            "timestamp": self._now(),
            "status": status,
        })

    def telemetry(self, level: str, source: str, message: str) -> dict[str, Any]:
        return self._request("POST", "/api/v1/telemetry", json={
            "event_id": str(uuid4()),
            "application_id": self.settings.application_id,
            "agent_id": self.settings.agent_id,
            "timestamp": self._now(),
            "level": level,
            "source": source[:200],
            "message": message[:65536],
        })

    def claim_action(self) -> dict[str, Any] | None:
        result = self._request("POST", "/api/v1/agents/actions/claim", json={
            "application_id": self.settings.application_id,
            "agent_id": self.settings.agent_id,
        })
        return result.get("action")

    def action_result(self, action_id: str, status: str, evidence: list[str]) -> dict[str, Any]:
        return self._request("POST", f"/api/v1/agents/actions/{action_id}/result", json={
            "action_id": action_id,
            "status": status,
            "evidence": [redact(str(item))[:1000] for item in evidence[:20]],
            "timestamp": self._now(),
        })

    def verification(self, action_id: str, passed: bool, checks: list[dict[str, Any]]) -> dict[str, Any]:
        return self._request("POST", f"/api/v1/agents/actions/{action_id}/verification", json={
            "action_id": action_id,
            "passed": passed,
            "checks": [
                {
                    **check,
                    "name": redact(str(check.get("name", "verification check")))[:200],
                    "evidence": redact(str(check.get("evidence", "No evidence supplied.")))[:1000],
                }
                for check in checks[:20]
            ],
            "timestamp": self._now(),
        })

    def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        attempts = 4
        for attempt in range(attempts):
            try:
                response = self.client.request(method, path, **kwargs)
            except httpx.RequestError as error:
                if attempt == attempts - 1:
                    raise AgentAPIError(f"Backend request failed: {type(error).__name__}") from None
                time.sleep(min(2**attempt, 8) + random.uniform(0, 0.25))
                continue

            if response.status_code in {408, 425, 429, 500, 502, 503, 504} and attempt < attempts - 1:
                retry_after = response.headers.get("Retry-After", "")
                try:
                    delay = min(float(retry_after), 8) if retry_after else min(2**attempt, 8)
                except ValueError:
                    delay = min(2**attempt, 8)
                time.sleep(delay + random.uniform(0, 0.25))
                continue
            if response.is_error:
                detail = "Backend rejected request"
                try:
                    body = response.json()
                    detail = str(body.get("detail", detail))[:200]
                except ValueError:
                    pass
                raise AgentAPIError(f"HTTP {response.status_code}: {detail}", response.status_code)
            try:
                return response.json()
            except ValueError:
                raise AgentAPIError("Backend returned invalid JSON") from None
        raise AgentAPIError("Backend request failed after bounded retries")

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

