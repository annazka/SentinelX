# SentinelX

A dashboard for a self-healing security agent. It shows a failure being detected, diagnosed, contained, repaired and verified.

## Web application

Run `npm ci` and `npm run dev` from the repository root, then open `http://localhost:3000`. The landing page and sign-in live at `/`. Open the dashboard at `/dashboard` on the same origin. Its assets are bundled in `public/dashboard/`.

On Vercel, import the repository as a Next.js project with Root Directory `./`. Configure `SENTINELX_API_URL` with the FastAPI origin and set `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` for browser sign-in. For local development, set the same values in a root `.env.local` using [.env.example](.env.example). The browser configuration endpoint exposes those three values. Keep service credentials on the backend.

Add the Vercel web origin to the backend's `SENTINELX_ALLOWED_ORIGINS` and the web homepage URL to Supabase Auth's allowed confirmation redirect URLs. Run FastAPI as a persistent service for Autopilot and run the agent where it can reach the application being monitored.

| Path | Purpose |
| --- | --- |
| `app/` | Landing page, sign-in and browser configuration endpoint. `ascii-x.jsx` draws the X from log lines |
| `public/landing/` | Dashboard pictures on the landing page, taken with sample data |
| `public/dashboard/` | Dashboard, agent management and interactive X assets |
| `backend/` | FastAPI and Autopilot |
| `agent/` | Monitoring and mitigation on the application network |

## Live mode

To run an application on Autopilot, apply the current `backend/sql/policy_approval.sql` and `backend/sql/action_dispatch.sql` in Supabase in that order. Add its UUID to `SENTINELX_AUTOPILOT_APPLICATION_IDS` in `backend/.env` and restart the backend. The backend worker analyzes detected incidents, validates the proposed safeguard, and authorizes eligible actions even when the dashboard is closed. Existing proposals awaiting approval for the configured application are eligible too. The agent still verifies each action and reports the outcome. Remove the UUID and restart the backend to stop new Autopilot authorizations. Already authorized actions may still be picked up by the agent.
The dashboard reads application telemetry from the FastAPI backend.

1. Configure `backend/.env` and start the backend and local agent as described below.
2. Start the Next.js project from the root, then open the landing page.
3. Sign in, or create an account and confirm it by email if required. Register an application and an agent on the **Agents** page.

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

Register the target application and an agent in the dashboard. Run the agent on a machine that can reach the target health endpoints or read its logs. See the [agent integration guide](agent/README.md#real-application-integration) for setup and mitigation verification. For an existing deployment, move the former demo application UUID to `SENTINELX_RETIRED_APPLICATION_ID` and remove it from the Autopilot allowlist.
