import json
import socket
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import httpx

from sentinelx_agent.application import ApplicationIntegration
from sentinelx_agent.executor import ALLOWED_ACTIONS
from sentinelx_agent.gateway import ACTIONS, GatewayState, detect_framework, gateway_server, integration_contract


class GatewayTests(unittest.TestCase):
    def test_framework_detection(self):
        for framework, filename, content in (
            ("nextjs", "package.json", '{"dependencies":{"next":"16"}}'),
            ("express", "package.json", '{"dependencies":{"express":"5"}}'),
            ("fastapi", "requirements.txt", "fastapi>=0.110"),
            ("docker", "Dockerfile", "FROM python:3.12"),
        ):
            with self.subTest(framework=framework), tempfile.TemporaryDirectory() as directory:
                project = Path(directory)
                (project / filename).write_text(content)
                self.assertEqual(detect_framework(project), framework)

    def test_real_http_containment_and_rollback(self):
        for source in ACTIONS:
            with self.subTest(source=source), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                self.exercise(source, root)

    def exercise(self, source, root):
        dependency = {"healthy": True, "protected_calls": 0}

        class Target(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_GET(self):
                if self.path == "/private":
                    dependency["protected_calls"] += 1
                code = 503 if self.path == "/health" and not dependency["healthy"] else 200
                payload = json.dumps({"response": "actual application"}).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        with ThreadingHTTPServer(("127.0.0.1", 0), Target) as target:
            thread = threading.Thread(target=target.serve_forever, daemon=True)
            thread.start()
            try:
                with socket.socket() as sock:
                    sock.bind(("127.0.0.1", 0))
                    port = sock.getsockname()[1]
                config = {"framework": "fastapi", "upstream": f"http://127.0.0.1:{target.server_port}",
                          "port": port, "source": source, "health_path": "/health", "public_path": "/", "protected_path": "/private"}
                app_id, agent_id, action_id = str(uuid4()), str(uuid4()), str(uuid4())
                token = "a" * 40
                contract_path = root / "integration.json"
                contract_path.write_text(json.dumps(integration_contract(config, app_id)))
                settings = SimpleNamespace(application_integration=contract_path, application_id=app_id,
                                           agent_id=agent_id, application_control_token=token, application_probe_token="",
                                           action_timeout=3, emergency_stop_file=root / "stop")
                state_path = root / "gateway.sqlite"
                with gateway_server(config, state_path, token, app_id, agent_id):
                    origin = f"http://127.0.0.1:{port}"
                    with httpx.Client(base_url=origin, timeout=3) as client:
                        self.assertEqual(client.get("/private").status_code, 200)
                        initial_calls = dependency["protected_calls"]
                        self.assertEqual(client.post("/__sentinelx/apply", json={}).status_code, 401)
                        dependency["healthy"] = False
                        self.assertEqual(client.get("/__sentinelx/health").status_code, 503)
                        adapter = ApplicationIntegration(settings, set(ALLOWED_ACTIONS.values()))
                        try:
                            deadline = (datetime.now(timezone.utc) + timedelta(seconds=90)).isoformat()
                            result = adapter.execute(ACTIONS[source], action_id, deadline)
                            self.assertEqual(result["result"]["status"], "succeeded")
                            self.assertTrue(result["verification"]["passed"], result)
                            self.assertEqual(dependency["protected_calls"], initial_calls)
                            self.assertEqual(client.get("/").status_code, 200)
                            expected = 403 if source == "auth" else 503
                            self.assertEqual(client.get("/private").status_code, expected)
                            self.assertEqual(client.get("/__sentinelx/health").json()["status"], "contained")
                            self.assertTrue(GatewayState(state_path).active())
                            self.assertIn("confirmed rollback", adapter.rollback(ACTIONS[source], action_id)[0])
                            self.assertEqual(client.get("/private").status_code, 200)
                            self.assertFalse(GatewayState(state_path).active())
                        finally:
                            adapter.close()
            finally:
                target.shutdown()
                thread.join()


if __name__ == "__main__":
    unittest.main()
