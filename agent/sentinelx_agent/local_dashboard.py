"""Loopback-only dashboard with an authenticated proxy to the configured backend."""
from __future__ import annotations

import json
import mimetypes
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import httpx


ASSETS = Path(__file__).parent / "dashboard_assets"
FILES = {"index.html", "app.js", "data.js", "fleet.js", "live.js", "style.css", "favicon.svg"}


def serve(config: dict, backend_url: str, port: int, *, open_browser: bool = True) -> None:
    if not 1 <= port <= 65535:
        raise ValueError("Port must be between 1 and 65535.")
    origin = f"http://127.0.0.1:{port}"
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    origins = {origin, f"http://localhost:{port}"}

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
            webbrowser.open(origin)
        server.serve_forever()
