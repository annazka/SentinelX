# SentinelX Local Agent

The local agent sends authenticated heartbeat and telemetry requests to the FastAPI backend. It also polls for approved actions when a sandbox control URL and token are configured. Action execution is restricted to the three backend action types and an empty parameter object.

## Configure

1. Create an agent in the SentinelX dashboard and copy the Application ID, Agent ID, and one-time agent token.
2. Copy `.env.example` to `.env` and fill in those values.
3. Set `SENTINELX_BACKEND_URL` to the backend base URL. Use HTTPS when the backend is not local. When the agent runs in Compose and the backend runs on the host, use `http://host.docker.internal:8000`.
4. Configure optional log files and health checks. Health check sources must use the backend's scenario names: `auth`, `database`, or `external_api`.

Example health checks:

```json
[{"name":"auth","url":"http://127.0.0.1:8090/health/authentication_failure","source":"auth"},{"name":"database","url":"http://127.0.0.1:8090/health/database_failure","source":"database"},{"name":"external_api","url":"http://127.0.0.1:8090/health/external_api_failure","source":"external_api"}]
```

## Run locally

From the `agent` directory, create and activate a virtual environment, install `requirements.txt`, then run:

```powershell
python -m sentinelx_agent.main
```

The agent sends heartbeat every 30 seconds by default, collects telemetry every 15 seconds, and retries transient backend failures a bounded number of times. Logs are redacted before upload.

## Action safety

Action polling stays disabled unless both `SENTINELX_SANDBOX_CONTROL_URL` and `SENTINELX_SANDBOX_CONTROL_TOKEN` are set. The agent only accepts `enable_fail_closed`, `enter_database_limited_mode`, and `open_circuit_breaker`; action parameters must be empty. Create the file named by `SENTINELX_EMERGENCY_STOP_FILE` to reject new actions. Action IDs are recorded in a local SQLite file so an action is not executed twice after a repeated claim or restart.

## WebSocket status

The current backend branch exposes REST endpoints for heartbeat, telemetry, and action dispatch. It does not yet expose an agent WebSocket endpoint. The agent uses the available REST contract until Nibi adds and documents the WebSocket handshake and message contract.
