# Dashboard WebSocket

Connect to `/api/v1/ws/dashboard`. The browser sends its Supabase user access token and requested application as the first message, within ten seconds:

```json
{"type":"dashboard.hello","data":{"application_id":"uuid","access_token":"user-access-token"}}
```

Use WSS outside local development. The backend verifies the user and application ownership before sending data. Reconnect with a fresh access token when authorization expires.

Every authenticated server event contains `type`, `event_id`, `application_id`, `timestamp`, and `data`. The initial events are `dashboard.ready` followed by `dashboard.snapshot`. The snapshot contains `application`, `agents`, `logs`, `incidents`, `actions`, `approvals`, `verification_results`, and `sandbox`. It includes the latest 100 logs and 100 incidents; long log messages are previewed at 4096 characters. Use REST for detailed history and incident reports.

| Event | Data |
| --- | --- |
| `agent.status_changed` | Agent status including `connection_status` (`online`/`offline`) |
| `log.created` | Redacted telemetry event |
| `incident.updated` | Incident record |
| `action.updated` | Mitigation action record |
| `approval.recorded` | Approval record |
| `verification.completed` | Verification record |
| `sandbox.updated` | `status`, the sandbox state or `null` when unavailable |
| `dashboard.pong` | Empty object in response to `{"type":"dashboard.ping"}` |
| `dashboard.error` | Error code and optional `retryable` flag |

The MVP backend checks persisted changes approximately every three seconds, including state written through either agent transport or REST. Upsert each received record in frontend state by its entity ID. On reconnection, replace local state with the new snapshot. Use the agent's `connection_status` for online/offline and `status` for reported health. Approval, trigger, and reset requests continue to use authenticated REST endpoints.
