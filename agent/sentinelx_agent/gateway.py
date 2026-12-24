"""Framework-independent HTTP gateway SDK for a real upstream application."""
from __future__ import annotations

import hmac
import json
import posixpath
import sqlite3
import threading
from contextlib import closing, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

import httpx

from .application import local_path


PREFIX = "/__sentinelx"
ACTIONS = {"auth": "enable_fail_closed", "external_api": "open_circuit_breaker"}
HOP_HEADERS = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
               "te", "trailer", "transfer-encoding", "upgrade", "host", "content-length"}


def detect_framework(project: Path) -> str:
    manifest = project / "package.json"
    if manifest.exists():
        package = json.loads(manifest.read_text(encoding="utf-8"))
        dependencies = {**package.get("dependencies", {}), **package.get("devDependencies", {})}
        if "next" in dependencies:
            return "nextjs"
        if "express" in dependencies:
            return "express"
    for filename in ("requirements.txt", "pyproject.toml"):
        path = project / filename
        if path.exists() and "fastapi" in path.read_text(encoding="utf-8").lower():
            return "fastapi"
    if any((project / name).exists() for name in ("Dockerfile", "compose.yaml", "compose.yml", "docker-compose.yml", "docker-compose.yaml")):
        return "docker"
    raise ValueError("Framework not detected. Specify --framework nextjs, fastapi, express or docker.")


def route_matches(path: str, prefix: str) -> bool:
    path, prefix = path.casefold(), prefix.casefold()
    return path == prefix or path.startswith(prefix + "/")


def canonical_path(value: str) -> str:
    local_path(value)
    path = unquote(urlsplit(value).path)
    if "%" in path or "\\" in path or "//" in path or any(part in {".", ".."} for part in path.split("/")):
        raise ValueError("Use a canonical application path.")
    return posixpath.normpath(path)


def validate_gateway(config: dict) -> None:
    url = urlsplit(config["upstream"])
    if url.scheme not in {"http", "https"} or not url.hostname or url.path not in {"", "/"} or url.query or url.fragment or url.username or url.password:
        raise ValueError("Gateway upstream must be an HTTP(S) origin.")
    if url.scheme == "http" and url.hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("Use HTTPS for non-local upstreams.")
    if config["source"] not in ACTIONS:
        raise ValueError("Gateway safeguards support authentication and external API failures.")
    if not 1024 <= config["port"] <= 65535:
        raise ValueError("Gateway port must be between 1024 and 65535.")
    if url.hostname in {"127.0.0.1", "localhost", "::1"} and (url.port or (443 if url.scheme == "https" else 80)) == config["port"]:
        raise ValueError("The gateway and application must use different ports.")
    protected = config["protected_path"]
    if protected == "/" or canonical_path(protected) != protected or route_matches(protected, PREFIX):
        raise ValueError("Choose a non-root, canonical protected route.")
    for name in ("health_path", "public_path"):
        path = canonical_path(config[name])
        if route_matches(path, PREFIX) or route_matches(path, protected):
            raise ValueError("Health and public probes must be separate from the protected route.")


def integration_contract(config: dict, application_id: str) -> dict:
    action = ACTIONS[config["source"]]
    expected = 403 if config["source"] == "auth" else 503
    return {
        "application_id": application_id,
        "base_url": f"http://127.0.0.1:{config['port']}",
        "actions": {
            action: {
                "apply_path": f"{PREFIX}/apply",
                "rollback_path": f"{PREFIX}/rollback",
                "checks": [
                    {"name": "public_route_available", "category": "functionality", "path": config["public_path"], "expected_status": 200},
                    {"name": "protected_route_blocked", "category": "security", "path": config["protected_path"], "expected_status": expected,
                     "expected_json": {"error": "sentinelx_safeguard_active"}},
                ],
            }
        },
    }


class GatewayState:
    """Journal each action, so replay or rollback cannot accidentally reopen a newer safeguard."""
    def __init__(self, path: Path):
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS actions (id TEXT PRIMARY KEY, state TEXT NOT NULL)")

    def active(self) -> bool:
        with closing(sqlite3.connect(self.path)) as db:
            return bool(db.execute("SELECT 1 FROM actions WHERE state = 'applied' LIMIT 1").fetchone())

    def change(self, action_id: str, apply: bool) -> bool:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT state FROM actions WHERE id = ?", (action_id,)).fetchone()
            if apply:
                if row and row[0] == "rolled_back":
                    return False
                db.execute("INSERT OR IGNORE INTO actions VALUES (?, 'applied')", (action_id,))
            else:
                db.execute("INSERT INTO actions VALUES (?, 'rolled_back') ON CONFLICT(id) DO UPDATE SET state = 'rolled_back'", (action_id,))
            return True

    def restore(self) -> None:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE actions SET state = 'rolled_back' WHERE state = 'applied'")


@contextmanager
def gateway_server(config: dict, state_path: Path, token: str, application_id: str, agent_id: str):
    validate_gateway(config)
    if len(token) < 32:
        raise ValueError("Gateway control token is missing.")
    state = GatewayState(state_path)
    client = httpx.Client(timeout=10, follow_redirects=False, trust_env=False)
    upstream = config["upstream"].rstrip("/")
    host = f"127.0.0.1:{config['port']}"

    class Gateway(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def reply(self, code: int, body: dict):
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        def body(self) -> bytes:
            if self.headers.get("Transfer-Encoding"):
                raise ValueError("Chunked request bodies are not supported.")
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 <= length <= 8 * 1024 * 1024:
                raise ValueError("Request body exceeds gateway limit.")
            return self.rfile.read(length)

        def control(self, path: str):
            if path == f"{PREFIX}/health" and self.command == "GET":
                dependency_status = None
                try:
                    dependency = client.get(upstream + config["health_path"])
                    dependency_status = dependency.status_code
                    if dependency.status_code == 200:
                        return self.reply(200, {"status": "healthy", "protected": state.active()})
                except httpx.RequestError:
                    pass
                try:
                    if state.active() and client.get(upstream + config["public_path"]).status_code == 200:
                        return self.reply(200, {"status": "contained", "dependency_status": dependency_status})
                except httpx.RequestError:
                    pass
                return self.reply(503, {"status": "dependency_unavailable"})
            if path not in {f"{PREFIX}/apply", f"{PREFIX}/rollback"} or self.command != "POST":
                return self.reply(404, {"error": "not_found"})
            if not hmac.compare_digest(self.headers.get("Authorization", ""), f"Bearer {token}"):
                return self.reply(401, {"error": "unauthorized"})
            try:
                payload = json.loads(self.body())
                if payload["application_id"] != application_id or payload["agent_id"] != agent_id:
                    return self.reply(403, {"error": "identity_mismatch"})
                from uuid import UUID
                action_id = str(UUID(payload["action_id"]))
            except (ValueError, KeyError, TypeError):
                return self.reply(400, {"error": "invalid_action"})
            applying = path.endswith("/apply")
            if not state.change(action_id, applying):
                return self.reply(409, {"error": "action_already_rolled_back"})
            return self.reply(200, {"action_id": action_id, "applied" if applying else "rolled_back": True})

        def dispatch(self):
            if self.headers.get("Host") not in {host, f"localhost:{config['port']}"}:
                return self.reply(403, {"error": "invalid_host"})
            try:
                path = canonical_path(self.path)
            except ValueError:
                return self.reply(400, {"error": "invalid_path"})
            if route_matches(path, PREFIX):
                return self.control(path)
            if route_matches(path, config["protected_path"]) and state.active():
                code = 403 if config["source"] == "auth" else 503
                return self.reply(code, {"error": "sentinelx_safeguard_active"})
            if self.headers.get("Upgrade"):
                return self.reply(501, {"error": "protocol_not_supported"})
            try:
                body = self.body()
                connection_headers = {item.strip().lower() for item in self.headers.get("Connection", "").split(",")}
                headers = [(k, v) for k, v in self.headers.items() if k.lower() not in HOP_HEADERS | connection_headers]
                with httpx.Client(timeout=10, follow_redirects=False, trust_env=False) as request_client:
                    response = request_client.request(self.command, upstream + self.path, headers=headers, content=body)
            except ValueError:
                return self.reply(400, {"error": "invalid_body"})
            except httpx.RequestError:
                return self.reply(502, {"error": "upstream_unavailable"})
            self.send_response(response.status_code)
            for key, value in response.headers.multi_items():
                if key.lower() not in HOP_HEADERS | {"content-encoding"}:
                    self.send_header(key, value)
            self.send_header("Content-Length", str(len(response.content)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(response.content)

        do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = dispatch

    try:
        with ThreadingHTTPServer(("127.0.0.1", config["port"]), Gateway) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            print(f"SentinelX {config['framework']} gateway: http://{host}", flush=True)
            try:
                yield server
            finally:
                server.shutdown()
                thread.join(timeout=5)
    finally:
        client.close()
