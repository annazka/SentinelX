import json
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

from sentinelx_agent.api import AgentAPIError
from sentinelx_agent.executor import ActionExecutor, ALLOWED_ACTIONS


class ApplicationExecutorTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        root = Path(self.directory.name)
        self.application_id = str(uuid4())
        self.agent_id = str(uuid4())
        self.applied = set()
        self.mutations = []
        self.fail_probe = False
        self.fail_rollback = False
        self.control_token = "test-control-" + "x" * 32
        fixture = self

        class Target(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self, status, data):
                payload = json.dumps(data).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def do_POST(self):
                if self.headers.get("Authorization") != f"Bearer {fixture.control_token}":
                    return self.reply(401, {})
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if body["application_id"] != fixture.application_id or body["agent_id"] != fixture.agent_id:
                    return self.reply(403, {})
                _, _, action, operation = self.path.split("/")
                fixture.mutations.append((action, operation))
                if operation == "apply":
                    fixture.applied.add(action)
                    self.reply(200, {"action_id": body["action_id"], "applied": True})
                elif fixture.fail_rollback:
                    self.reply(500, {})
                else:
                    fixture.applied.discard(action)
                    self.reply(200, {"action_id": body["action_id"], "rolled_back": True})

            def do_GET(self):
                if self.headers.get("Authorization"):
                    return self.reply(403, {})
                _, _, action, probe = self.path.split("/")
                if action not in fixture.applied:
                    return self.reply(503, {})
                if probe == "security":
                    return self.reply(200, {"safe": not fixture.fail_probe})
                self.reply(200, {"healthy": True})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Target)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        actions = {}
        for action in ALLOWED_ACTIONS.values():
            actions[action] = {
                "apply_path": f"/actions/{action}/apply",
                "rollback_path": f"/actions/{action}/rollback",
                "checks": [
                    {"name": "functional", "category": "functionality", "path": f"/probe/{action}/functional", "expected_status": 200, "expected_json": {"healthy": True}},
                    {"name": "safe", "category": "security", "path": f"/probe/{action}/security", "expected_status": 200, "expected_json": {"safe": True}},
                ],
            }
        self.config = root / "integration.json"
        self.config.write_text(json.dumps({"application_id": self.application_id,
                                           "base_url": f"http://127.0.0.1:{self.server.server_port}", "actions": actions}), encoding="utf-8")
        self.settings = SimpleNamespace(application_id=self.application_id, agent_id=self.agent_id,
                                       application_integration=self.config, application_control_token=self.control_token,
                                       application_probe_token="", action_timeout=2, state_path=root / "actions.sqlite",
                                       emergency_stop_file=root / "stop")
        self.api = Mock()
        self.executor = ActionExecutor(self.settings, self.api)

    def tearDown(self):
        self.executor.close()
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()
        self.directory.cleanup()

    def action(self, action_type="enable_fail_closed"):
        return {"action_type": action_type, "action_id": str(uuid4()), "application_id": self.application_id,
                "agent_id": self.agent_id, "status": "executing", "requires_approval": True, "parameters": {},
                "execution_deadline_at": (datetime.now(timezone.utc) + timedelta(seconds=100)).isoformat()}

    def test_all_eight_actions_apply_and_verify_over_http(self):
        for action in ALLOWED_ACTIONS.values():
            with self.subTest(action=action):
                claim = self.action(action)
                self.executor.process(claim)
                self.assertEqual(self.api.action_result.call_args.args[1], "succeeded")
                self.assertTrue(self.api.verification.call_args.args[1])
                self.assertIn(action, self.applied)
                self.executor.process(claim)
                self.assertEqual(self.mutations.count((action, "apply")), 1)

    def test_failed_security_probe_rolls_back_and_reports_failed_verification(self):
        self.fail_probe = True
        claim = self.action()
        self.executor.process(claim)
        self.assertNotIn(claim["action_type"], self.applied)
        self.assertIn("Application confirmed rollback for this action ID.", self.api.action_result.call_args.args[2])
        self.assertFalse(self.api.verification.call_args.args[1])

    def test_failed_rollback_is_reported(self):
        self.fail_probe = self.fail_rollback = True
        self.executor.process(self.action())
        self.assertIn("manual escalation", self.api.action_result.call_args.args[2][-1])
        self.assertFalse(self.api.verification.call_args.args[1])

    def test_wrong_identity_and_emergency_stop_do_not_mutate_target(self):
        self.executor.process({**self.action(), "application_id": str(uuid4())})
        self.assertEqual(self.api.action_result.call_args.args[1], "rejected")
        self.settings.emergency_stop_file.touch()
        self.executor.process(self.action())
        self.assertEqual(self.api.action_result.call_args.args[1], "rejected")
        self.assertEqual(self.mutations, [])

    def test_verification_delivery_retries_without_reexecution(self):
        claim = self.action()
        self.api.verification.side_effect = AgentAPIError("temporary connection failure")
        with self.assertRaises(AgentAPIError):
            self.executor.process(claim)
        self.api.verification.side_effect = None
        self.executor.close()
        self.executor = ActionExecutor(self.settings, self.api)
        self.executor.retry_pending()
        self.assertTrue(self.api.verification.call_args.args[1])
        self.assertEqual(self.mutations.count((claim["action_type"], "apply")), 1)
        self.assertEqual(self.executor.store.pending(), [])

    def test_interrupted_application_action_recovers_via_rollback(self):
        claim = self.action()
        self.applied.add(claim["action_type"])
        self.executor.store.put_if_absent(claim["action_id"], {
            **claim, "phase": "reserved", "integration_target": self.executor.application.fingerprint,
        })
        self.executor.close()
        self.executor = ActionExecutor(self.settings, self.api)
        self.executor.recover_interrupted()
        self.assertNotIn(claim["action_type"], self.applied)
        self.executor.retry_pending()
        self.assertEqual(self.api.action_result.call_args.args[1], "failed")


if __name__ == "__main__":
    unittest.main()
