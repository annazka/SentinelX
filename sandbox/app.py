from __future__ import annotations

import os
import secrets
from threading import RLock
from typing import Literal
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from scenarios import apply_mitigation, initial_behavior, verify_scenario


Scenario = Literal[
    "authentication_failure", "database_failure", "external_api_failure", "resource_exhaustion",
    "sensitive_error_exposure", "transaction_corruption", "race_condition", "unhandled_exception",
]
ACTION_SCENARIOS = {
    "enable_fail_closed": "authentication_failure",
    "enter_database_limited_mode": "database_failure",
    "open_circuit_breaker": "external_api_failure",
    "apply_resource_limits": "resource_exhaustion",
    "enable_safe_error_handler": "sensitive_error_exposure",
    "rollback_failed_transaction": "transaction_corruption",
    "enforce_idempotency_guard": "race_condition",
    "enable_exception_validation": "unhandled_exception",
}
APPLICATION_ID = os.getenv("SENTINELX_SANDBOX_APPLICATION_ID", "")
CONTROL_TOKEN = os.getenv("SENTINELX_SANDBOX_CONTROL_TOKEN", "")
if not APPLICATION_ID or len(CONTROL_TOKEN) < 32:
    raise RuntimeError("Set SENTINELX_SANDBOX_APPLICATION_ID and SENTINELX_SANDBOX_CONTROL_TOKEN")

app = FastAPI(title="SentinelX Isolated Sandbox", version="0.1.0")
bearer = HTTPBearer(auto_error=False)
lock = RLock()
state = {scenario: {"failing": False, "mitigated": False} for scenario in ACTION_SCENARIOS.values()}
behaviors = {scenario: initial_behavior(scenario) for scenario in state}


class TriggerRequest(BaseModel):
    scenario: Scenario


class ActionRequest(BaseModel):
    action_id: UUID
    application_id: UUID
    agent_id: UUID


class ResetRequest(BaseModel):
    scenario: Scenario | None = None


def require_control_token(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> None:
    if credentials is None or not secrets.compare_digest(credentials.credentials, CONTROL_TOKEN):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sandbox control token required")


def require_application(application_id: UUID) -> None:
    if str(application_id) != APPLICATION_ID:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sandbox application not found")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "healthy", "service": "sentinelx-sandbox"}


@app.get("/health/{scenario}")
def scenario_health(scenario: Scenario) -> dict[str, str | bool]:
    with lock:
        item = state[scenario]
        checks = verify_scenario(scenario, item, behaviors[scenario])
        if not all(check["passed"] for check in checks):
            raise HTTPException(status_code=503, detail={
                "scenario": scenario,
                "failed_checks": [
                    {"name": check["name"], "evidence": check["evidence"]}
                    for check in checks if not check["passed"]
                ],
            })
        return {"status": "healthy", "scenario": scenario, "mitigated": item["mitigated"]}


@app.post("/api/v1/applications/{application_id}/sandbox/trigger", dependencies=[Depends(require_control_token)])
def trigger(application_id: UUID, request: TriggerRequest) -> dict[str, object]:
    require_application(application_id)
    with lock:
        state[request.scenario] = {"failing": True, "mitigated": False}
        behaviors[request.scenario] = initial_behavior(request.scenario, failing=True)
    return {"application_id": str(application_id), "scenario": request.scenario, "status": "triggered"}


@app.post("/api/v1/applications/{application_id}/sandbox/reset", dependencies=[Depends(require_control_token)])
def reset(application_id: UUID, request: ResetRequest | None = None) -> dict[str, object]:
    require_application(application_id)
    scenario = request.scenario if request else None
    with lock:
        targets = [scenario] if scenario else list(state)
        for target in targets:
            state[target] = {"failing": False, "mitigated": False}
            behaviors[target] = initial_behavior(target)
    return {"application_id": str(application_id), "reset": targets}


@app.get("/api/v1/applications/{application_id}/sandbox/status", dependencies=[Depends(require_control_token)])
def sandbox_status(application_id: UUID) -> dict[str, object]:
    require_application(application_id)
    with lock:
        return {"application_id": str(application_id), "scenarios": {key: dict(value) for key, value in state.items()}}


@app.post("/internal/actions/{action_type}", dependencies=[Depends(require_control_token)])
def execute_action(action_type: str, request: ActionRequest) -> dict[str, object]:
    scenario = ACTION_SCENARIOS.get(action_type)
    if scenario is None:
        raise HTTPException(status_code=422, detail="Action is not in the sandbox allowlist")
    require_application(request.application_id)
    with lock:
        item = state[scenario]
        if not item["failing"]:
            raise HTTPException(status_code=409, detail="The matching scenario is not currently failing")
        before = verify_scenario(scenario, item, behaviors[scenario])
        apply_mitigation(scenario, behaviors[scenario])
        item["mitigated"] = True
        checks = verify_scenario(scenario, item, behaviors[scenario])
    return {
        "evidence": [f"Sandbox mitigation applied for {scenario}.", f"action_id={request.action_id}"]
                    + [f"Before: {check['evidence']}" for check in before],
        "checks": checks,
    }


@app.post("/internal/verify/{action_type}", dependencies=[Depends(require_control_token)])
def verify_action(action_type: str, request: ActionRequest) -> dict[str, object]:
    scenario = ACTION_SCENARIOS.get(action_type)
    if scenario is None:
        raise HTTPException(status_code=422, detail="Action is not in the sandbox allowlist")
    require_application(request.application_id)
    with lock:
        checks = verify_scenario(scenario, state[scenario], behaviors[scenario])
        return {"passed": all(check["passed"] for check in checks), "checks": checks}


@app.post("/internal/rollback/{action_type}", dependencies=[Depends(require_control_token)])
def rollback(action_type: str) -> dict[str, list[str]]:
    scenario = ACTION_SCENARIOS.get(action_type)
    if scenario is None:
        raise HTTPException(status_code=422, detail="Action is not in the sandbox allowlist")
    with lock:
        state[scenario] = {"failing": True, "mitigated": False}
        behaviors[scenario] = initial_behavior(scenario, failing=True)
    return {"evidence": [f"Sandbox rollback restored the pre-action failure state for {scenario}."]}

