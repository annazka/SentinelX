"""The login service of the demo shop. shop.py starts it as a separate process."""

import hashlib
import hmac
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# Sample account. It exists only inside this demo.
ACCOUNTS = {"customer@example.com": "sample-password"}
KEY = os.environ["DEMO_SESSION_KEY"].encode()


def sign(email):
    return f"{email}|{hmac.new(KEY, email.encode(), hashlib.sha256).hexdigest()}"


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.reply(200, {"ok": True})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        if self.path == "/login":
            email = str(body.get("email", ""))
            known = ACCOUNTS.get(email)
            valid = known is not None and hmac.compare_digest(known.encode(), str(body.get("password", "")).encode())
            self.reply(200, {"session": sign(email)} if valid else {"session": None})
        elif self.path == "/verify":
            session = str(body.get("session", ""))
            email = session.split("|")[0]
            valid = email in ACCOUNTS and hmac.compare_digest(sign(email).encode(), session.encode())
            self.reply(200, {"email": email if valid else None})
        else:
            self.reply(404, {})

    def reply(self, status, data):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    # The shop holds the other end of stdin, so this process ends with it.
    sys.stdin.read()
