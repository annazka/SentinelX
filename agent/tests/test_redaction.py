import unittest

from sentinelx_agent.redaction import redact


class RedactionTests(unittest.TestCase):
    def test_redacts_credentials_and_agent_tokens(self):
        value = 'password="hunter2" Authorization: Bearer sx_abc123 token=eyJabc.def.ghi'
        result = redact(value)
        self.assertNotIn("hunter2", result)
        self.assertNotIn("sx_abc123", result)
        self.assertNotIn("eyJabc.def.ghi", result)
        self.assertGreaterEqual(result.count("[REDACTED]"), 3)

    def test_redacts_password_in_url(self):
        self.assertEqual(redact("postgres://user:secret@db:5432/app"), "postgres://user:[REDACTED]@db:5432/app")


if __name__ == "__main__":
    unittest.main()
