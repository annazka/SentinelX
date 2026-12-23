# SentinelX

A dashboard for a self-healing security agent. It shows a failure being detected, diagnosed, contained, repaired and verified.

**Status: simulation by default.** Live mode connects to the FastAPI backend, real local agent, and sandbox. The backend and agent have passed eight sandbox scenarios.

## Public landing page

The Next.js landing page is in `landing/`. From that folder run `npm ci` and `npm run dev`, then open `http://localhost:3000`. The dashboard remains the static app at the repository root.

Deploy the landing page as a Next.js project using `landing/` as its root. Set `SENTINELX_DASHBOARD_UPSTREAM` to the dashboard asset host before building. The dashboard asset host must serve only the dashboard's public files, including its configured public `config.js`. Locally the upstream defaults to `http://127.0.0.1:5178/`. Visitors enter through the landing page, which serves the console under `/dashboard/index.html` on the same origin so sign-in carries across. Add the public landing origin to the backend's `SENTINELX_ALLOWED_ORIGINS` and to Supabase Auth's allowed confirmation redirect URLs for registration.

## Run
Open `index.html` in a browser for the standalone dashboard. The interactive X lives on the Next.js landing page. It uses a flat preview when 3D is unavailable.

## Try it
1. **Simulate login failure** on the Overview.
2. In **Sandbox**, choose **Stall payments**. The agent stops and waits for your approval.
3. In **Sandbox**, turn on **Make the next repair fail** and run any failure. A test fails, the repair is rolled back and the service stays closed. **Reset sandbox** starts over.
4. In **Sandbox**, choose **Disconnect agent** to see the dashboard without live data.
5. In **Incidents**, filter the list, open a report and download it. The averages above it cover the incidents on this page.
6. In **Agents**, register an application and an agent. In the simulation these exist only until you reload.

## Files
| File | What to change there |
| --- | --- |
| `data.js` | Services, failure scenarios and policy rules |
| `config.js` | Backend address. Empty means simulation |
| `live.js` | The connection to the backend |
| `fleet.js` | The Agents page: applications, agents, tokens and the installation guide |
| `app.js` | Incident flow (`runScenario`) and rendering |
| `x3d.js` | Interactive 3D X used on the landing page |
| `style.css` | Colours (top of the file) and layout |
| `index.html` | Page structure |

## The X
Select a service on the landing page to preview a failure in its arm of the X. The four controls simulate the web server, login, payments, and database. The dashboard shows actual service status and incident progress as text and metrics.

## Live mode

To run an application on Autopilot, apply the current `backend/sql/policy_approval.sql` and `backend/sql/action_dispatch.sql` in Supabase in that order. Add its UUID to `SENTINELX_AUTOPILOT_APPLICATION_IDS` in `backend/.env` and restart the backend. The backend worker analyzes detected incidents, validates the proposed safeguard, and authorizes eligible actions even when the dashboard is closed. Existing proposals awaiting approval for the configured application are eligible too. The agent still verifies each action and reports the outcome. Remove the UUID and restart the backend to stop new Autopilot authorizations. Already authorized actions may still be picked up by the agent.
The dashboard can also run on the FastAPI backend instead of the simulation. The label at the top then says **Live, sandbox** or **Live, real application**.

1. Configure `backend/.env` and start the backend, sandbox and local agent as described below.
2. From `backend/`, run `python scripts/serve_dashboard.py` using the backend virtual environment, then open `http://127.0.0.1:5178`. The server exposes only dashboard assets and generates the browser configuration using the Supabase URL and publishable key.
3. Sign in, or choose **Create an account**. If Supabase asks for email confirmation, its Site URL must be the address of this dashboard. Then register an application and an agent on the **Agents** page.

For a separately hosted dashboard, fill in `config.js` with the backend address, Supabase URL and publishable key, and configure `SENTINELX_ALLOWED_ORIGINS` in the backend. Add `?demo` to the address to open the simulation.

What the dashboard does with the backend:

| When | Request |
| --- | --- |
| Every 2.5 seconds while the tab is visible | `GET /applications` (until one is found), `/applications/{id}/agents`, `/applications/{id}/logs`, `/applications/{id}/sandbox/status`, `/incidents`, `/incidents/{id}/report` |
| A new incident has never been analysed | `POST /incidents/{id}/analyze`, once. This calls Gemini. After a failure you choose **Analyze again** |
| An action has been proposed | `POST /actions/{id}/validate` |
| You decide | `POST /actions/{id}/approve` or `/reject` |
| You open Incidents | `GET /incidents/{id}/report` for the latest 20 incidents, once per status, for the averages |
| You use the Agents page | `POST /applications`, `/applications/{id}/agents`, and `/applications/{id}/agents/{agent_id}/rotate` or `/revoke` |
| You use the Sandbox page | `POST /applications/{id}/sandbox/trigger` or `/reset` |

Select a registered application using the dashboard application selector. An agent counts as offline after 120 seconds without a heartbeat, as in the backend. The chart reads response times from the agent's health check logs. For real targets, configure the local agent using the [application integration guide](agent/README.md#real-application-integration). Sandbox controls are available only for the configured sandbox application.

The backend keeps one open incident per kind of failure. An incident that was rejected or failed stays open, so that failure cannot be started again until the incident is closed in the database. Resetting the sandbox does not close it.

**Mean time to detect** runs from the first log line attached to an incident to its detection. **Mean time to recover** runs from detection until every check passed. **Safeguards that worked** leaves out rejected and blocked actions. CPU and memory are those of the computer the agent runs on.

`live.js` turns the backend's answers into the objects that `app.js` draws. Text from logs and AI goes through `esc()` before it reaches the page.

## Local agent and sandbox

The Python agent and isolated Docker sandbox are documented in [agent/README.md](agent/README.md) and [sandbox/README.md](sandbox/README.md). Configure `backend/.env` from `backend/.env.example`; copy the application ID and sandbox token from `sandbox/.env.example` into a project-root `.env`; then set the agent ID and one-time agent token in `agent/.env`. Start the local backend, agent, and sandbox together with:

```powershell
docker compose -f docker-compose.sandbox.yml up --build
```

The backend API is bound to `127.0.0.1:8000`; sandbox control is bound to `127.0.0.1:8090`. The sandbox supports eight scenario IDs listed in its README and requires a server-side bearer token for control requests. Apply the SQL scripts to the configured Supabase project before starting the stack.
