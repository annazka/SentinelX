# Agent WebSocket

Connect to `/api/v1/agents/ws` using `Authorization: Bearer <agent token>` in the handshake. Use WSS outside local development.

The backend resolves the application and agent from the active token before accepting the connection. The first message must be `agent.hello` within ten seconds, with matching `application_id`, `agent_id`, and `agent_version`. The backend responds with `agent.ready` and the matching application and agent IDs.

## Envelope

Every message contains `type`, UUID `message_id`, RFC3339 `sent_at`, and an object `data`. For telemetry, `message_id` must equal `data.event_id`. Preserve both identifiers when retrying the event.

| Agent message | Data |
| --- | --- |
| `agent.hello` | `application_id`, `agent_id`, `agent_version` |
| `heartbeat` | Same body as `POST /api/v1/agents/heartbeat` |
| `telemetry` | Same body as `POST /api/v1/telemetry` |
| `action.result` | Same body as `POST /api/v1/agents/actions/{id}/result` |
| `action.verification` | Same body as `POST /api/v1/agents/actions/{id}/verification` |

The backend acknowledges these operations using `ack` with the original `message_id` and `data.result` containing the REST response payload. Errors use the original message ID when available, with `data.code` and `data.retryable`.

After the first accepted heartbeat, the backend checks for approved actions every three seconds. `action.dispatch` has an `ActionRecord` as its data, with the original action ID, `executing` status, and execution deadline. The local agent should retain its persistent action-ID deduplication and retry result/verification delivery when necessary. Reconnecting can deliver the same executing action again.

Send a heartbeat every 30 seconds. The server closes a connection after 120 seconds without an accepted heartbeat. Invalid or revoked tokens are rejected, and an authenticated connection whose token becomes invalid receives `agent.stop` before being closed.

REST endpoints remain available as the fallback transport.
