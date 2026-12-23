import os
import unittest
from uuid import UUID

os.environ.setdefault("SENTINELX_SANDBOX_APPLICATION_ID", "11111111-1111-4111-8111-111111111111")
os.environ.setdefault("SENTINELX_SANDBOX_CONTROL_TOKEN", "test-sandbox-token-12345678901234567890")

from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

import app as sandbox_app
from app import ActionRequest, TriggerRequest, execute_action, require_control_token, reset, scenario_health, trigger


class SandboxTests(unittest.TestCase):
    def setUp(self):
        self.application_id = os.environ["SENTINELX_SANDBOX_APPLICATION_ID"]
        reset(UUID(self.application_id))

    def test_control_requires_token(self):
        with self.assertRaises(HTTPException) as error:
            require_control_token(None)
        self.assertEqual(error.exception.status_code, 401)
        require_control_token(HTTPAuthorizationCredentials(
            scheme="Bearer", credentials=os.environ["SENTINELX_SANDBOX_CONTROL_TOKEN"]
        ))

    def test_trigger_mitigate_and_reset(self):
        application_id = UUID(self.application_id)
        agent_id = UUID("22222222-2222-4222-8222-222222222222")
        action_id = UUID("33333333-3333-4333-8333-333333333333")
        result = trigger(application_id, TriggerRequest(scenario="authentication_failure"))
        self.assertEqual(result["status"], "triggered")
        with self.assertRaises(HTTPException) as error:
            scenario_health("authentication_failure")
        self.assertEqual(error.exception.status_code, 503)

        action = execute_action("enable_fail_closed", ActionRequest(
            action_id=action_id, application_id=application_id, agent_id=agent_id
        ))
        self.assertTrue(all(check["passed"] for check in action["checks"]))
        self.assertEqual(scenario_health("authentication_failure")["status"], "healthy")
        self.assertEqual(reset(application_id)["reset"], list(sandbox_app.state))


if __name__ == "__main__":
    unittest.main()
