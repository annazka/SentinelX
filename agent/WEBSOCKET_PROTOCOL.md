# Proposed agent WebSocket contract

The current `feat/api-contract` backend branch has REST endpoints but no WebSocket route. This document proposes a minimal contract for Nibi's backend implementation; the agent should switch to it only after the backend route is available. REST remains the current fallback.

## Connection

- Route: `GET /api/v1/agents/ws` upgraded to WebSocket.
- Agent authenticates with `Authorization: Bearer <agent token>` during the handshake.
- Backend validates token, application ID, agent ID, and revocation state before accepting the socket.
- Use `wss://` outside local development.
- Backend closes the connection after 120 seconds without an agent heartbeat.

## Envelope

```json
{
  "type": "telemetry",
  "message_id": "UUID",
  "sent_at": "RFC3339 timestamp",
  "data": {}
}
```

`message_id` is unique per event and is the idempotency key. Every client event that is persisted or advances an action must receive an `ack` or `error` with the same `message_id`.

## Message types

Agent to backend:

- `agent.hello`: application ID, agent ID, and agent version.
- `heartbeat`: the same fields and status as `POST /api/v1/agents/heartbeat`.
- `telemetry`: the same fields as `POST /api/v1/telemetry`.
- `action.result`: the same body as the REST action result endpoint.
- `action.verification`: the same body as the REST verification endpoint.

Backend to agent:

- `agent.ready`: confirms identity and connection.
- `action.dispatch`: an already authorized `ActionRecord` in `executing` status; it must follow the same local allowlist and parameter validation as REST dispatch.
- `ack`: confirms processing of one `message_id`.
- `error`: includes a stable error code and whether the client may retry.
- `agent.stop`: asks the agent to stop accepting new actions.

The backend should only dispatch an action after policy validation and user approval. Agent execution remains at-most-once by `action_id`; the existing SQLite action store applies to WebSocket messages too. Event and action payloads should reuse the existing Pydantic schemas to avoid maintaining a second validation contract.
