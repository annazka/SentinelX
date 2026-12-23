# SentinelX

A dashboard for a self-healing security agent. It shows a failure being detected, diagnosed, contained, repaired and verified.

## Install and monitor your application

Install Git, Python 3.10+ and pipx. Then install the CLI:

```sh
pipx install "git+https://github.com/annazka/SentinelX.git#subdirectory=agent"
```

From the actual application directory, run:

```sh
sentinelx init
sentinelx start
```

Use `sentinelx init --signup` if you need an account. Choose a real health-check URL and source in the interactive setup. In a second terminal, in the same project directory:

```sh
sentinelx status
sentinelx dashboard
```

The dashboard is served only on `http://127.0.0.1:3000`. If that port is occupied, use `sentinelx dashboard --port 3001`. Sign in with your SentinelX account. Configuration is stored in the project's ignored `.sentinelx/` directory. Read the [agent integration guide](agent/README.md#real-application-integration) to implement apply, rollback and verification endpoints, then run `sentinelx integrate application.integration.json` before restarting the agent.

## Web deployment

Deploy the documentation site from the repository root on Vercel. Configure `SENTINELX_API_URL`, `SUPABASE_URL`, and `SUPABASE_PUBLISHABLE_KEY`. The CLI reads these public values at `/api/config`. The agent and authenticated dashboard run on the user's machine. Backend requests from the local dashboard are forwarded to FastAPI by a loopback-only server. The FastAPI backend and Supabase continue to handle detection, storage, authentication and Autopilot.

For local development, run `npm run dev -- --port 3001` from the repository root with a configured `.env.local`, install the CLI with `pip install -e ./agent`, and use `sentinelx init --config-url http://127.0.0.1:3001/api/config` in the target application directory.

## Live mode

To run an application on Autopilot, apply the current `backend/sql/policy_approval.sql` and `backend/sql/action_dispatch.sql` in Supabase in that order. Add its UUID to `SENTINELX_AUTOPILOT_APPLICATION_IDS` in `backend/.env` and restart the backend. The backend worker analyzes detected incidents, validates the proposed safeguard, and authorizes eligible actions even when the dashboard is closed. Existing proposals awaiting approval for the configured application are eligible too. The agent still verifies each action and reports the outcome. Remove the UUID and restart the backend to stop new Autopilot authorizations. Already authorized actions may still be picked up by the agent.
The dashboard reads application telemetry from the FastAPI backend.

Run the agent and local dashboard as shown above. Sign in with the account used during initialization.

What the dashboard does with the backend:

| When | Request |
| --- | --- |
| Every 2.5 seconds while the tab is visible | `GET /applications` (until one is found), `/applications/{id}/agents`, `/applications/{id}/logs`, `/incidents`, `/incidents/{id}/report` |
| A new incident has never been analysed | `POST /incidents/{id}/analyze`, once. This calls Gemini. After a failure you choose **Analyze again** |
| An action has been proposed | `POST /actions/{id}/validate` |
| You decide | `POST /actions/{id}/approve` or `/reject` |
| You open Incidents | `GET /incidents/{id}/report` for the latest 20 incidents, once per status, for the averages |
| You use the Agents page | `POST /applications`, `/applications/{id}/agents`, and `/applications/{id}/agents/{agent_id}/rotate` or `/revoke` |

Select a registered application using the dashboard application selector. An agent counts as offline after 120 seconds without a heartbeat, as in the backend. The chart reads response times from the agent's health check logs. For real targets, configure the local agent using the [application integration guide](agent/README.md#real-application-integration).

The backend keeps one open incident per kind of failure. An incident that was rejected or failed stays open, so that failure cannot be started again until the incident is closed in the database.

**Mean time to detect** runs from the first log line attached to an incident to its detection. **Mean time to recover** runs from detection until every check passed. **Safeguards that worked** leaves out rejected and blocked actions. CPU and memory are those of the computer the agent runs on.

`live.js` turns the backend's answers into the objects that `app.js` draws. Text from logs and AI goes through `esc()` before it reaches the page.

## Application agent

Register the target application and an agent with `sentinelx init`. Run the agent on a machine that can reach the target health endpoints or read its logs. See the [agent integration guide](agent/README.md#real-application-integration) for setup and mitigation verification. For an existing deployment, move the former demo application UUID to `SENTINELX_RETIRED_APPLICATION_ID` and remove it from the Autopilot allowlist.
