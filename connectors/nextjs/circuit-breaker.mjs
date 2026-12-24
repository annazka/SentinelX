import { createHash, timingSafeEqual } from "node:crypto";

const uuid = /^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i;
const reply = (data, status = 200) => Response.json(data, {
  status, headers: { "Cache-Control": "no-store" },
});
const digest = (text) => createHash("sha256").update(text).digest();

export function createCircuitBreaker({ databaseUrl, databaseKey, applicationId, agentId, controlToken, request = fetch }) {
  const database = new URL(databaseUrl);
  if (database.protocol !== "https:" || database.username || database.password ||
      database.pathname !== "/" || database.search || database.hash ||
      !uuid.test(applicationId) || !uuid.test(agentId) || !databaseKey || controlToken?.length < 32 || !controlToken) {
    throw new Error("Invalid circuit breaker configuration.");
  }
  const app = applicationId.toLowerCase();
  const agent = agentId.toLowerCase();
  const expected = digest(`Bearer ${controlToken}`);

  async function rpc(name, args) {
    const response = await request(new URL(`/rest/v1/rpc/${name}`, database), {
      method: "POST",
      headers: { apikey: databaseKey, "Content-Type": "application/json" },
      body: JSON.stringify({ p_application_id: app, ...args }),
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(5000),
    });
    if (!response.ok) throw new Error("Breaker storage unavailable.");
    const result = await response.json();
    if (typeof result !== "boolean") throw new Error("Invalid breaker storage response.");
    return result;
  }

  function mutate(apply) {
    return async (req) => {
      if (!timingSafeEqual(digest(req.headers.get("Authorization") || ""), expected)) {
        return reply({ error: "unauthorized" }, 401);
      }
      let body;
      try {
        const text = await req.text();
        if (text.length > 1024) return reply({ error: "invalid_action" }, 400);
        body = JSON.parse(text);
      } catch {
        return reply({ error: "invalid_action" }, 400);
      }
      if (typeof body?.action_id !== "string" || !uuid.test(body.action_id)) {
        return reply({ error: "invalid_action" }, 400);
      }
      if (body.application_id?.toLowerCase?.() !== app || body.agent_id?.toLowerCase?.() !== agent) {
        return reply({ error: "identity_mismatch" }, 403);
      }
      try {
        const accepted = await rpc("sentinelx_breaker_change", { p_action_id: body.action_id, p_apply: apply });
        if (!accepted) return reply({ error: "action_already_rolled_back" }, 409);
        return reply({ action_id: body.action_id, [apply ? "applied" : "rolled_back"]: true });
      } catch {
        return reply({ error: "breaker_storage_unavailable" }, 503);
      }
    };
  }

  return {
    apply: mutate(true),
    rollback: mutate(false),
    async guard(callUpstream) {
      let open;
      try {
        open = await rpc("sentinelx_breaker_open", {});
      } catch {
        return reply({ error: "breaker_storage_unavailable" }, 503);
      }
      if (open) return reply({ error: "sentinelx_safeguard_active" }, 503);
      return callUpstream();
    },
  };
}
