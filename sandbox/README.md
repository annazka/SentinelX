# SentinelX Docker sandbox

This service simulates the three backend scenario IDs inside one isolated container. It does not mount the Docker socket or touch host services.

## Control endpoints

All control routes require `Authorization: Bearer <SENTINELX_SANDBOX_CONTROL_TOKEN>` and the configured Application ID.

- `POST /api/v1/applications/{application_id}/sandbox/trigger` with `{"scenario":"authentication_failure"}` (also `database_failure`, `external_api_failure`).
- `POST /api/v1/applications/{application_id}/sandbox/reset` with `{}` to reset all scenarios, or a scenario body to reset one.
- `GET /api/v1/applications/{application_id}/sandbox/status` to inspect current sandbox state.

The agent checks `/health/authentication_failure`, `/health/database_failure`, and `/health/external_api_failure`. Each trigger returns HTTP 503 until the matching allowlisted action is applied. The sandbox action endpoints are internal to the Compose network and require the same control token.

## Backend integration

Nibi's backend should expose the dashboard-facing trigger/reset/status API and forward those operations to `http://sentinelx-sandbox:8090` in the Compose network, using the sandbox control token from environment configuration. The current backend branch does not yet contain those routes. Keep the sandbox token server-side; do not return it to the browser.
