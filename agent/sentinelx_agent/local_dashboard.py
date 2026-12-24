"""Loopback-only dashboard with an authenticated proxy to the configured backend."""
from __future__ import annotations

import json
import hmac
import mimetypes
import secrets
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from .local_session import save_session


ASSETS = Path(__file__).parent / "dashboard_assets"
FILES = {"index.html", "app.js", "data.js", "fleet.js", "live.js", "style.css", "favicon.svg"}


def serve(config: dict, backend_url: str, port: int, *, open_browser: bool = True, session_path: Path | None = None) -> None:
    if not 1 <= port <= 65535:
        raise ValueError("Port must be between 1 and 65535.")
    origin = f"http://127.0.0.1:{port}"
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    origins = {origin, f"http://localhost:{port}"}
    bootstrap = secrets.token_urlsafe(32) if session_path and session_path.is_file() else None
    proof = None
    session_lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def respond(self, status: int, payload: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(payload)

        def do_GET(self):
            self.handle_request()

        def do_HEAD(self):
            self.handle_request()

        def do_POST(self):
            self.handle_request()

        def handle_request(self):
            if self.headers.get("Host") not in hosts:
                self.send_error(403)
                return
            path = urlsplit(self.path)
            if path.scheme or path.netloc or not path.path.startswith("/"):
                self.send_error(400)
                return
            if path.path.startswith("/api/v1/"):
                self.proxy()
                return
            if path.path in {"/local-session/bootstrap", "/local-session/renew", "/local-session/logout"}:
                self.local_session(path.path.rsplit("/", 1)[-1])
                return
            if self.command not in {"GET", "HEAD"}:
                self.send_error(405)
                return
            name = path.path.lstrip("/") or "index.html"
            if name == "config.js":
                hostname = self.headers["Host"]
                public = {
                    "apiUrl": f"http://{hostname}",
                    "backendUrl": backend_url,
                    "supabaseUrl": config["supabaseUrl"],
                    "supabaseKey": config["supabaseKey"],
                    "applicationId": config["applicationId"],
                    "source": config["source"],
                }
                payload = ("const CONFIG = " + json.dumps(public) + ";\n").encode()
                self.respond(200, payload, "application/javascript; charset=utf-8")
            elif name in FILES:
                self.respond(200, (ASSETS / name).read_bytes(), mimetypes.guess_type(name)[0] or "application/octet-stream")
            else:
                self.send_error(404)

        def local_session(self, operation):
            nonlocal bootstrap, proof
            if self.command != "POST" or self.headers.get("Origin") not in origins:
                self.send_error(403)
                return
            credential = self.headers.get("Authorization", "").removeprefix("Bearer ")
            with session_lock:
                expected = bootstrap if operation == "bootstrap" else proof
                if not expected or not hmac.compare_digest(credential.encode(), expected.encode()):
                    self.respond(401, b'{"detail":"Local session unavailable."}', "application/json")
                    return
                if operation == "bootstrap":
                    bootstrap = None
                if operation == "logout":
                    proof = None
                    session_path.unlink(missing_ok=True)
                    self.respond(200, b"{}", "application/json")
                    return
                try:
                    saved = json.loads(session_path.read_text(encoding="utf-8"))
                    response = httpx.post(f"{config['supabaseUrl']}/auth/v1/token?grant_type=refresh_token",
                                          headers={"apikey": config["supabaseKey"]}, json=saved, timeout=10)
                    if not response.is_success:
                        status = 401 if response.status_code in {400, 401, 403} else 503
                        self.respond(status, b'{"detail":"CLI session could not be refreshed."}', "application/json")
                        return
                    auth = response.json()
                    save_session(session_path, auth)
                    proof = proof or secrets.token_urlsafe(32)
                    data = {"access_token": auth["access_token"], "expires_in": auth["expires_in"], "localProof": proof}
                    self.respond(200, json.dumps(data).encode(), "application/json")
                except (httpx.RequestError, OSError, KeyError, ValueError):
                    self.respond(503, b'{"detail":"CLI session unavailable."}', "application/json")
        def proxy(self):
            if self.command not in {"GET", "POST"}:
                self.send_error(405)
                return
            incoming_origin = self.headers.get("Origin")
            if incoming_origin and incoming_origin not in origins:
                self.send_error(403)
                return
            if self.command == "POST" and incoming_origin not in origins:
                self.send_error(403)
                return
            authorization = self.headers.get("Authorization", "")
            if not authorization.startswith("Bearer "):
                self.respond(401, b'{"detail":"Sign in first."}', "application/json")
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 <= length <= 1_048_576:
                    self.send_error(413)
                    return
                data = self.rfile.read(length) if self.command == "POST" else None
                with httpx.Client(timeout=245, follow_redirects=False) as client:
                    upstream = client.request(
                        self.command, backend_url.rstrip("/") + self.path,
                        headers={"Authorization": authorization, "Content-Type": "application/json"},
                        content=data,
                    )
                self.respond(upstream.status_code, upstream.content, upstream.headers.get("Content-Type", "application/json"))
            except httpx.RequestError:
                self.respond(503, b'{"detail":"Backend unavailable."}', "application/json")
            except ValueError:
                self.send_error(400)

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        print(f"Dashboard: {origin} (Ctrl+C to stop)", flush=True)
        if open_browser:
            webbrowser.open(f"{origin}/#session={bootstrap}" if bootstrap else origin)
        server.serve_forever()
