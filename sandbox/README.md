# SentinelX Docker sandbox

This service simulates eight backend scenario IDs inside one isolated container. It exercises bounded in-memory application behaviors and uses a synthetic secret marker for error-exposure tests. It does not mount the Docker socket or touch host services.

## Control endpoints

All control routes require `Authorization: Bearer <SENTINELX_SANDBOX_CONTROL_TOKEN>` and the configured Application ID.

- `POST /api/v1/applications/{application_id}/sandbox/trigger` with a scenario ID from the table below, for example `{"scenario":"authentication_failure"}`.
- `POST /api/v1/applications/{application_id}/sandbox/reset` with `{}` to reset all scenarios, or a scenario body to reset one.
- `GET /api/v1/applications/{application_id}/sandbox/status` to inspect current sandbox state.

The agent checks `/health/{scenario}`. Each trigger causes a failing health check until the matching allowlisted action restores the modeled behavior. The sandbox action and independent verification endpoints are internal to the Compose network and require the same control token.

| Scenario | Allowed action | Verification |
| --- | --- | --- |
| `authentication_failure` | `enable_fail_closed` | Service availability and denied unauthenticated access (modeled) |
| `database_failure` | `enter_database_limited_mode` | Restricted service and blocked unsafe writes (modeled) |
| `external_api_failure` | `open_circuit_breaker` | Fallback availability and bounded upstream attempts (modeled) |
| `resource_exhaustion` | `apply_resource_limits` | Bounded resource allocation and quota rejection |
| `sensitive_error_exposure` | `enable_safe_error_handler` | Valid requests work; error responses omit the synthetic credential |
| `transaction_corruption` | `rollback_failed_transaction` | Ledger balance restored and interrupted test transfer rolled back |
| `race_condition` | `enforce_idempotency_guard` | Two concurrent requests produce a single operation effect |
| `unhandled_exception` | `enable_exception_validation` | Valid request succeeds; missing parameter gets HTTP 422 |

`POST /internal/verify/{action_type}` takes the same scoped body as the action endpoint and returns the measured probe checks. The agent runs it after the mitigation call.

## Backend integration

The backend exposes dashboard-facing trigger/reset/status routes and forwards them to `http://sentinelx-sandbox:8090` in the Compose network using the configured sandbox control token. Keep the sandbox token server-side.
