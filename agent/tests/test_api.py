import unittest
from uuid import UUID

import httpx

from sentinelx_agent.api import AgentAPI
from sentinelx_agent.config import Settings


class AgentAPITests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            backend_url="http://localhost:8000",
            application_id="11111111-1111-4111-8111-111111111111",
            agent_id="22222222-2222-4222-8222-222222222222",
            agent_token="sx_test-token-123456789012345678901234567890",
            heartbeat_interval=30,
            telemetry_interval=15,
            action_poll_interval=5,
            request_timeout=1,
            log_files=(),
            health_checks=(),
            metrics_enabled=False,
            cpu_warning_percent=90,
            memory_warning_percent=90,
            sandbox_control_url="",
            sandbox_control_token="",
            emergency_stop_file=__import__("pathlib").Path(".stop"),
            action_timeout=20,
            state_path=__import__("pathlib").Path("agent.sqlite"),
        )

    def test_heartbeat_uses_agent_token_and_backend_contract(self):
        def handler(request):
            self.assertEqual(request.url.path, "/api/v1/agents/heartbeat")
            self.assertEqual(request.headers["authorization"], "Bearer sx_test-token-123456789012345678901234567890")
            payload = __import__("json").loads(request.content)
            self.assertEqual(payload["application_id"], self.settings.application_id)
            self.assertEqual(payload["agent_id"], self.settings.agent_id)
            self.assertEqual(payload["status"], "healthy")
            UUID(payload["application_id"])
            return httpx.Response(200, json={"status": "healthy"})

        api = AgentAPI(self.settings, transport=httpx.MockTransport(handler))
        try:
            self.assertEqual(api.heartbeat()["status"], "healthy")
        finally:
            api.close()


if __name__ == "__main__":
    unittest.main()
