# SentinelX circuit breaker for a hosted Next.js app

Use a Vercel preview for an application you control. Apply [circuit-breaker.sql](circuit-breaker.sql) in the app's Supabase project. Copy `circuit-breaker.mjs` to `lib/sentinelx-breaker.mjs` and create a server-only module:

```js
import "server-only";
import { createCircuitBreaker } from "./sentinelx-breaker.mjs";

export const breaker = createCircuitBreaker({
  databaseUrl: process.env.SUPABASE_URL,
  databaseKey: process.env.SUPABASE_SECRET_KEY,
  applicationId: process.env.SENTINELX_APPLICATION_ID,
  agentId: process.env.SENTINELX_AGENT_ID,
  controlToken: process.env.SENTINELX_CONTROL_TOKEN,
});
```

After `sentinelx init`, use the application and agent IDs from `.sentinelx/.env`. Generate a dedicated random control token of at least 32 characters. Put it and the Supabase secret in the Vercel project's server environment. Use the control token when the CLI prompts for it. Keep the Supabase secret server-side.

In `app/api/sentinelx/apply/route.js`, export `POST = breaker.apply`. In `app/api/sentinelx/rollback/route.js`, export `POST = breaker.rollback`. Import `breaker` from the server-only module in both files. Use the Node.js runtime.

Wrap the actual upstream call on the route to protect with `return breaker.guard(() => callUpstream(request))`, after the route's own authentication and authorization. The guard short-circuits with HTTP 503 while open and also stops calls if state storage is unavailable. Each authorized action has its own durable record. Rolling back one action preserves any other active containment. Calls already in flight can complete.

Configure a read-only dependency health check, an unaffected public route and the actual guarded route in [the integration contract](application.integration.example.json). If the guarded route needs a probe account, configure `authenticated: true` and supply a separate low-privilege probe token. From the initialized project:

```sh
sentinelx integrate application.integration.json
sentinelx start
```

In separate terminals run `sentinelx autopilot on` and `sentinelx dashboard`. From the public staging domain, verify the public route stays at HTTP 200 and the guarded route responds with HTTP 503 plus `sentinelx_safeguard_active`. A failed verification triggers rollback automatically. After a successful containment, release it by calling the authenticated rollback endpoint with the recorded action ID once the dependency is healthy, then check the guarded route again. `sentinelx restore` applies to the local gateway only.
