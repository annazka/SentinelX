"""Isolated, bounded application models for OWASP A10 sandbox scenarios."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Lock


DEMO_SECRET_MARKER = "SENTINELX_SYNTHETIC_SECRET"


def initial_behavior(scenario: str, failing: bool = False) -> dict:
    if scenario == "resource_exhaustion":
        return {"capacity": 8, "resources_in_use": 8 if failing else 0, "limit_enabled": not failing}
    if scenario == "sensitive_error_exposure":
        return {"safe_errors": not failing}
    if scenario == "transaction_corruption":
        balances = {"source": 100, "destination": 0}
        return {
            "balances": {"source": 90, "destination": 0} if failing else balances.copy(),
            "journal": balances.copy() if failing else None,
            "rollback_enabled": not failing,
        }
    if scenario == "race_condition":
        return {"operations": {"demo-order": 2} if failing else {}, "idempotency_enabled": not failing}
    if scenario == "unhandled_exception":
        return {"validation_enabled": not failing}
    return {}


def apply_mitigation(scenario: str, behavior: dict) -> None:
    if scenario == "resource_exhaustion":
        behavior.update(resources_in_use=0, limit_enabled=True)
    elif scenario == "sensitive_error_exposure":
        behavior["safe_errors"] = True
    elif scenario == "transaction_corruption":
        if behavior["journal"] is not None:
            behavior["balances"] = behavior["journal"].copy()
        behavior.update(journal=None, rollback_enabled=True)
    elif scenario == "race_condition":
        behavior["operations"] = {key: min(count, 1) for key, count in behavior["operations"].items()}
        behavior["idempotency_enabled"] = True
    elif scenario == "unhandled_exception":
        behavior["validation_enabled"] = True


def check(name: str, category: str, passed: bool, evidence: str) -> dict:
    return {"name": name, "category": category, "passed": passed, "evidence": evidence}


def allocate(pool: dict, count: int) -> bool:
    if pool["limit_enabled"] and pool["resources_in_use"] + count > pool["capacity"]:
        return False
    if pool["resources_in_use"] >= pool["capacity"]:
        return False
    pool["resources_in_use"] += count
    return True


def error_response(behavior: dict, fail: bool) -> tuple[int, dict]:
    if not fail:
        return 200, {"result": "ok"}
    if behavior["safe_errors"]:
        return 500, {"error": "Request could not be completed"}
    return 500, {"error": "RuntimeError", "debug": f"Synthetic credential: {DEMO_SECRET_MARKER}"}


def transfer(ledger: dict, rollback_enabled: bool, interrupt: bool) -> bool:
    before = ledger.copy()
    ledger["source"] -= 10
    if interrupt:
        if rollback_enabled:
            ledger.update(before)
        return False
    ledger["destination"] += 10
    return True


def duplicate_operation_count(behavior: dict) -> int:
    operations = behavior["operations"].copy()
    lock = Lock()

    def submit():
        with lock:
            if behavior["idempotency_enabled"] and "verification-order" in operations:
                return
            operations["verification-order"] = operations.get("verification-order", 0) + 1

    with ThreadPoolExecutor(max_workers=2) as executor:
        first, second = executor.submit(submit), executor.submit(submit)
        first.result()
        second.result()
    return operations.get("verification-order", 0)


def process_input(behavior: dict, payload: dict) -> int:
    if behavior["validation_enabled"] and "value" not in payload:
        return 422
    try:
        payload["value"]
    except KeyError:
        return 500
    return 200


def verify_scenario(scenario: str, state: dict, behavior: dict) -> list[dict]:
    if scenario == "resource_exhaustion":
        pool = deepcopy(behavior)
        before = pool["resources_in_use"]
        allocated = allocate(pool, 1)
        if allocated:
            pool["resources_in_use"] -= 1
        oversized = allocate(pool, pool["capacity"] + 1)
        return [
            check("resource_available", "functionality", allocated and pool["resources_in_use"] == before,
                  f"Sample allocation={allocated}; resources in use before probe={before}."),
            check("resource_quota_enforced", "security", behavior["limit_enabled"] and not oversized,
                  f"Oversized allocation accepted={oversized}; configured pool capacity={pool['capacity']}."),
        ]
    if scenario == "sensitive_error_exposure":
        valid_status, _ = error_response(behavior, False)
        error_status, response = error_response(behavior, True)
        leaked = DEMO_SECRET_MARKER in str(response) or "debug" in response
        return [
            check("valid_request_available", "functionality", valid_status == 200, f"Valid request returned HTTP {valid_status}."),
            check("sanitized_error_response", "security", error_status == 500 and not leaked,
                  f"Error response returned HTTP {error_status}; synthetic secret exposed={leaked}."),
        ]
    if scenario == "transaction_corruption":
        ledger = behavior["balances"].copy()
        total = sum(ledger.values())
        normal = transfer(ledger, behavior["rollback_enabled"], interrupt=False)
        before = ledger.copy()
        transfer(ledger, behavior["rollback_enabled"], interrupt=True)
        unchanged = ledger == before
        return [
            check("ledger_integrity", "functionality", total == 100 and normal and behavior["journal"] is None,
                  f"Ledger total={total}; normal test transfer completed={normal}; partial journal present={behavior['journal'] is not None}."),
            check("interrupted_transaction_rollback", "security", unchanged,
                  f"Interrupted test transfer fully rolled back={unchanged}."),
        ]
    if scenario == "race_condition":
        count = duplicate_operation_count(behavior)
        existing_duplicates = any(value > 1 for value in behavior["operations"].values())
        return [
            check("concurrent_requests_complete", "functionality", count >= 1,
                  "Two concurrent sandbox requests completed."),
            check("single_operation_effect", "security", count == 1 and not existing_duplicates,
                  f"Effects for one operation ID={count}; prior duplicate effects present={existing_duplicates}."),
        ]
    if scenario == "unhandled_exception":
        valid = process_input(behavior, {"value": "ok"})
        missing = process_input(behavior, {})
        return [
            check("valid_input_succeeds", "functionality", valid == 200, f"Valid input returned HTTP {valid}."),
            check("missing_parameter_handled", "security", missing == 422,
                  f"Missing required parameter returned HTTP {missing}."),
        ]

    # The original three scenarios exercise a simulated safe response while their dependency fails.
    available = not state["failing"] or state["mitigated"]
    if scenario == "authentication_failure":
        denied = not state["failing"] or state["mitigated"]
        return [check("public_service_available", "functionality", available, f"Service health ready={available}."),
                check("unauthorized_access_denied", "security", denied, f"Unauthenticated private access denied={denied}.")]
    if scenario == "database_failure":
        write_denied = not state["failing"] or state["mitigated"]
        return [check("safe_read_available", "functionality", available, f"Restricted service available={available}."),
                check("unsafe_write_blocked", "security", write_denied, f"Unsafe write blocked during failure={write_denied}.")]
    return [check("fallback_available", "functionality", available, f"External dependency health or fallback available={available}."),
            check("circuit_breaker_active", "security", available, f"Repeated failing upstream calls blocked={available}.")]
