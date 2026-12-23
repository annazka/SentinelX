import os
import unittest
from uuid import UUID

os.environ.setdefault("SENTINELX_SANDBOX_APPLICATION_ID", "11111111-1111-4111-8111-111111111111")
os.environ.setdefault("SENTINELX_SANDBOX_CONTROL_TOKEN", "test-sandbox-token-12345678901234567890")

from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

import app as sandbox_app
from app import ActionRequest, TriggerRequest, execute_action, require_control_token, reset, scenario_health, trigger, verify_action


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

    def test_extended_a10_scenarios_verify_behavior(self):
        application_id = UUID(self.application_id)
        request = ActionRequest(
            action_id=UUID("33333333-3333-4333-8333-333333333333"),
            application_id=application_id, agent_id=UUID("22222222-2222-4222-8222-222222222222"),
        )
        cases = {
            "apply_resource_limits": "resource_exhaustion",
            "enable_safe_error_handler": "sensitive_error_exposure",
            "rollback_failed_transaction": "transaction_corruption",
            "enforce_idempotency_guard": "race_condition",
            "enable_exception_validation": "unhandled_exception",
        }
        for action, scenario in cases.items():
            with self.subTest(scenario=scenario):
                trigger(application_id, TriggerRequest(scenario=scenario))
                with self.assertRaises(HTTPException) as failure:
                    scenario_health(scenario)
                self.assertEqual(failure.exception.status_code, 503)
                self.assertFalse(verify_action(action, request)["passed"])
                applied = execute_action(action, request)
                self.assertTrue(any(evidence.startswith("Before:") for evidence in applied["evidence"]))
                result = verify_action(action, request)
                self.assertTrue(result["passed"], result["checks"])
                self.assertEqual({item["category"] for item in result["checks"]}, {"functionality", "security"})
                self.assertEqual(scenario_health(scenario)["status"], "healthy")
                if scenario == "transaction_corruption":
                    self.assertEqual(sandbox_app.behaviors[scenario]["balances"], {"source": 100, "destination": 0})
                if scenario == "race_condition":
                    self.assertEqual(sandbox_app.behaviors[scenario]["operations"]["demo-order"], 1)
                reset(application_id)


if __name__ == "__main__":
    unittest.main()
