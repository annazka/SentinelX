import unittest

from sentinelx_agent.executor import ALLOWED_ACTIONS, ActionExecutor


class ExecutorValidationTests(unittest.TestCase):
    def test_only_backend_action_types_are_allowed(self):
        self.assertEqual(set(ALLOWED_ACTIONS.values()), {
            "enable_fail_closed",
            "enter_database_limited_mode",
            "open_circuit_breaker",
            "apply_resource_limits",
            "enable_safe_error_handler",
            "rollback_failed_transaction",
            "enforce_idempotency_guard",
            "enable_exception_validation",
        })

    def test_verification_requires_both_functionality_and_security_checks(self):
        valid = [
            {"name": "health", "category": "functionality", "passed": True, "evidence": "HTTP 200"},
            {"name": "access", "category": "security", "passed": True, "evidence": "denied without credentials"},
        ]
        self.assertTrue(ActionExecutor._valid_checks(valid))
        self.assertFalse(ActionExecutor._valid_checks(valid[:1]))
        self.assertFalse(ActionExecutor._valid_checks([{**valid[0], "category": "system"}]))

    def test_invalid_action_deadline_is_expired(self):
        self.assertTrue(ActionExecutor._expired("not-a-timestamp"))
        self.assertTrue(ActionExecutor._expired(None))


if __name__ == "__main__":
    unittest.main()
