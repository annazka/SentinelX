# SentinelX

A dashboard for a self-healing security agent. It shows a failure being detected, diagnosed, contained, repaired and verified.

**Dashboard status: simulation.** The dashboard still uses scripted incidents. A Python local agent, backend container setup, and isolated Docker sandbox are being added separately; dashboard integration is not included in this branch's Ahmad task.

## Run
Open `index.html` in a browser. There is nothing to install.

## Try it
1. **Simulate auth failure** on the Overview.
2. In **Sandbox**, choose **Stall payments**. The agent stops and waits for your approval.
3. In **Incidents**, open a report and download it.

## Files
| File | What to change there |
| --- | --- |
| `data.js` | Services, failure scenarios and policy rules |
| `app.js` | Incident flow (`runScenario`) and rendering |
| `style.css` | Colours (top of the file) and layout |
| `index.html` | Page structure |

## Connecting a real agent
`runScenario` in `app.js` plays an incident with timers. Replace those timers with events from the agent, and update:
- `state.status[service]`: `ok`, `down` or `guard` (blocked safely)
- `state.series[service]`: response times in ms, `null` when there is no response
- `inc.step`: 0 detect, 1 diagnose, 2 contain, 3 repair, 4 verify, 5 finished
- `inc.passed`: how many checks have passed

Then call `render()`. Escape any text that comes from logs or AI before showing it, because the page inserts it as HTML.

## Local agent and sandbox

The Python agent and isolated Docker sandbox are documented in [agent/README.md](agent/README.md). Configure `backend/.env` from `backend/.env.example`; copy the application ID and sandbox token from `sandbox/.env.example` into a project-root `.env`; then set the agent ID and one-time agent token in `agent/.env`. Start the local backend, agent, and sandbox together with:

```powershell
docker compose -f docker-compose.sandbox.yml up --build
```

The backend API is bound to `127.0.0.1:8000`; sandbox control is bound to `127.0.0.1:8090`. The sandbox requires its configured bearer token for trigger, reset, status, and action-control requests. The three scenario IDs match the backend contract: `authentication_failure`, `database_failure`, and `external_api_failure`. Apply the SQL files in `backend/sql/` to the configured Supabase project before starting the stack.
