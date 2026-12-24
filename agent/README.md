# SentinelX Local Agent

The dashboard reuses a saved CLI sign-in. For configurations created before session reuse, run `sentinelx login` once and reopen the dashboard. The refresh token stays in the ignored project directory and is handled by the localhost server.

## CLI quick start

Install with `pipx install "git+https://github.com/annazka/SentinelX.git#subdirectory=agent"`. From the application's directory, run `sentinelx init`, or first use `sentinelx init --signup` for a new account. Enter the actual health endpoint and optionally an existing log file. Then run `sentinelx start` and, from another terminal in the same directory, `sentinelx dashboard`. The dashboard binds to localhost only. Use `sentinelx status` to check the target and backend.

For an existing application-specific mitigation contract, run `sentinelx integrate application.integration.json` and provide the dedicated control and optional probe token. The CLI validates the configuration locally. Test the actual endpoints before enabling Autopilot for the registered application on the backend.

### Automatic gateway SDK (Next.js, FastAPI, Express.js, Docker)

Start your actual application with its usual command (for example `npm run dev`, `uvicorn main:app`, `npm start`, or `docker compose up` with the application port published). In that project's directory:

```sh
sentinelx init
sentinelx integrate
sentinelx start
```

The CLI detects the framework from its manifest or Docker configuration. Supply the already-running application origin, an actual health route for its authentication or external API dependency, a public route that returns HTTP 200, and the real route prefix that should be contained during the failure. For ambiguous projects, use `sentinelx integrate --framework nextjs` (or `fastapi`, `express`, `docker`). For automation, use `--upstream`, `--source`, `--health-path`, `--public-path`, `--protected-path`, and optionally `--gateway-port`.

Use the application through `http://127.0.0.1:8088` (the default gateway port). Requests through the original application origin bypass the gateway. The local SDK forwards actual HTTP traffic, persists action state in `.sentinelx/gateway.sqlite`, and enforces fail-closed blocking (HTTP 403) for the configured authentication route or opens a circuit breaker (HTTP 503) for the configured external API route. The unaffected public route and protected route are tested independently by the existing agent.

In a second terminal, run `sentinelx autopilot on` using your SentinelX account, then `sentinelx dashboard`. The backend requires the `backend/sql/application_autopilot.sql` migration for owner opt-in. When the dependency has recovered, `sentinelx restore` checks the original health and public endpoints before releasing the local safeguard. `sentinelx autopilot off` stops new automatic authorizations.

This adapter is designed for local HTTP applications and testing. It does not insert framework-specific middleware into arbitrary code, restart Docker containers, repair application databases, or handle WebSocket upgrades. The application must supply a meaningful dependency health endpoint. For production use, traffic must pass through a deliberately deployed gateway or application-native safeguards; the bundled gateway listens only on loopback. Other action types still require the custom integration contract.

CLI projects monitor the configured application endpoints by default. Enable `SENTINELX_METRICS_ENABLED=true` in the project's `.sentinelx/.env` only when the agent runs on the application host and its CPU and memory readings represent that host. A monitoring-only agent reports that it cannot execute approved mitigations until application integration is configured.

The local agent sends authenticated heartbeat and telemetry requests to the FastAPI backend. It polls for approved actions when application execution is configured. Action execution is restricted to the eight backend action types and an empty parameter object.

## Configure

1. Register an application and agent using the authenticated `POST /api/v1/applications` and `POST /api/v1/applications/{application_id}/agents` endpoints in the backend's `/docs`. Copy the Application ID, Agent ID, and one-time agent token.
2. Copy `.env.example` to `.env` and fill in those values.
3. Set `SENTINELX_BACKEND_URL` to the backend base URL. Use HTTPS when the backend is not local. When the agent runs in Compose and the backend runs on the host, use `http://host.docker.internal:8000`.
4. Configure optional log files and health checks. Use `auth`, `database`, `external_api`, `resource_exhaustion`, `sensitive_error_exposure`, `transaction_corruption`, `race_condition`, or `unhandled_exception`. `SENTINELX_LOG_SOURCES_JSON` maps a log file to its source, for example `{"/var/log/myapp/transactions.log":"transaction_corruption"}`.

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

Action polling stays disabled unless execution is configured. The agent only accepts the eight actions listed in the scenario table. Action parameters must be empty and a valid execution deadline is required. Create the file named by `SENTINELX_EMERGENCY_STOP_FILE` to reject new actions. Action IDs and pending reports are recorded in a local SQLite file so an action is not executed twice after a repeated claim or restart. Use one agent process and state database per registered agent.


## Real application integration

Use a new application and agent registration for each real target. Monitor only by leaving execution configuration empty, or enable mitigation as follows:

1. Copy `application.integration.example.json` to a private file named `application.integration.json`. Replace the application ID and base URL. Set only the actions that the target actually supports and replace the illustrative paths and assertions with the target's implementation. The example covers all eight action types.
2. In the agent's `.env`, clear `SENTINELX_SANDBOX_CONTROL_URL` and `SENTINELX_SANDBOX_CONTROL_TOKEN`. Set `SENTINELX_APPLICATION_INTEGRATION=./application.integration.json` and `SENTINELX_APPLICATION_CONTROL_TOKEN` to a dedicated secret shared with the application. The target must use HTTPS unless it is on the local loopback interface. Optionally set `SENTINELX_APPLICATION_PROBE_TOKEN` for checks marked `"authenticated": true` that require a separate low-privilege account.
3. Configure `SENTINELX_HEALTH_CHECKS_JSON` and log source mappings to observe actual application health and logs. Health-check GET requests should be non-destructive and return HTTP 5xx when the named condition fails. Use dedicated test records for security and integrity probes.
4. Run the local agent and sign in to the dashboard with the application owner. When telemetry meets a detection rule, analyze the incident, validate the proposed mitigation and approve it. The agent applies only the locally configured action and verifies the outcome using the configured probes.

### Target application contract

Each configured action must implement two authenticated POST routes. Both receive `{"action_id":"...","application_id":"...","agent_id":"..."}`. The apply route returns `{"action_id":"...","applied":true}` after persisting a reversible application change. The rollback route returns `{"action_id":"...","rolled_back":true}` only after restoring the previous state or confirming that the action had already been rolled back or never applied. The application must authenticate the dedicated control token, authorize the registered identity, and journal the action ID durably, including the state needed to restore the change. Both operations must be idempotent, and applying an ID after it has been rolled back must be rejected. Rollback must preserve concurrent legitimate application changes and never undo another action's state. Use a safe compensating operation for transactions; do not restore corrupted data.

The agent calls separate application routes for verification. Each action needs at least one `functionality` and one `security` check, with an explicit expected HTTP status and optional `expected_json` top-level field/value assertions or `forbidden_text` markers. Check routes can be GET or POST with a fixed `body`; tests should be read-only or use isolated test data. Actual responses are compared by the agent. The control token is sent only to mutation routes. If applying the action is uncertain, any verification check fails, or a persisted execution was interrupted, the agent attempts rollback and records its confirmation or failure in the incident evidence. Failed checks lead to escalation in the existing backend workflow.

The example configuration is a contract template, not a claim that every application already implements these endpoints. Individual applications must provide the real safeguards and test their behavior on a staging instance before approval of live changes. SentinelX does not install application-specific recovery logic automatically.

## WebSocket status

The backend exposes both REST and an authenticated agent WebSocket. The current local agent uses the tested REST transport; the WebSocket contract is documented in `backend/AGENT_WEBSOCKET_PROTOCOL.md`.
