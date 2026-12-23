"""A small shop to break on purpose while SentinelX watches it.

    python shop.py            run the shop on http://127.0.0.1:4000
    python shop.py connect    write application.integration.json after sentinelx init

The shop has a deliberate flaw: when the login service is down, it skips the
login check and shows private orders to anyone. All data in it is made up.
"""

import hmac
import json
import os
import secrets
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import datetime
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / ".demo"
LOG = HERE / "shop.log"
PORT = int(os.environ.get("DEMO_PORT", "4000"))
LOGIN_PORT = PORT + 1
ACTION = "enable_fail_closed"
ORDERS = [
    {"customer": "Sample Customer A", "address": "12 Example Street", "item": "Morning blend, 2 bags", "total": "$24"},
    {"customer": "Sample Customer B", "address": "8 Placeholder Road", "item": "Pour-over kit", "total": "$38"},
    {"customer": "Sample Customer C", "address": "31 Test Avenue", "item": "Night decaf, 1 bag", "total": "$13"},
]


class LoginDown(Exception):
    pass


def read_json(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def write_json(path, data):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
    temporary.replace(path)


def control_token():
    DATA.mkdir(exist_ok=True)
    path = DATA / "control-token"
    if not path.exists():
        path.write_text(secrets.token_urlsafe(32), encoding="utf-8")
    return path.read_text(encoding="utf-8").strip()


class Log:
    def __init__(self):
        self.lock = threading.Lock()
        self.last_failure = 0.0
        self.clear()

    def clear(self):
        with self.lock:
            LOG.write_text("", encoding="utf-8")
            self.last_failure = 0.0

    def write(self, level, message):
        with self.lock, LOG.open("a", encoding="utf-8") as stream:
            stream.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {level} {message}\n")

    def failure(self, message):
        # Lines written just before a recovery reach the backend after it. Three
        # within a minute would open a second incident, so keep them sparse.
        with self.lock:
            if time.monotonic() - self.last_failure < 10:
                return
            self.last_failure = time.monotonic()
        self.write("ERROR", message)


class LoginService:
    def __init__(self):
        self.key = secrets.token_hex(32)
        self.process = None
        self.lock = threading.Lock()

    def start(self):
        with self.lock:
            if self.process and self.process.poll() is None:
                return
            self.process = subprocess.Popen(
                [sys.executable, str(HERE / "login_service.py"), str(LOGIN_PORT)],
                stdin=subprocess.PIPE, env={**os.environ, "DEMO_SESSION_KEY": self.key},
            )
        for _ in range(50):
            try:
                self.call("/")
                return
            except LoginDown:
                time.sleep(0.1)
        raise LoginDown("login service did not start")

    def stop(self):
        with self.lock:
            if self.process and self.process.poll() is None:
                self.process.kill()
                self.process.wait()

    def call(self, path, body=None):
        if self.process is None or self.process.poll() is not None:
            raise LoginDown("login service down: process is not running")
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(f"http://127.0.0.1:{LOGIN_PORT}{path}", data=data)
        try:
            with urllib.request.urlopen(request, timeout=2) as response:
                return json.load(response)
        except OSError as error:
            raise LoginDown(f"login service unavailable: {type(error).__name__}") from error


class Safeguard:
    """The fail-closed setting, with a journal of the actions that changed it."""

    def __init__(self):
        self.path = DATA / "journal.json"
        self.lock = threading.Lock()
        self.state = read_json(self.path, {"fail_closed": False, "owner": None, "actions": {}})

    @property
    def on(self):
        return self.state["fail_closed"]

    def _save(self, **changes):
        state = {**self.state, **changes}
        write_json(self.path, state)
        self.state = state

    def apply(self, action_id):
        with self.lock:
            entry = self.state["actions"].get(action_id)
            if entry:
                return entry["status"] == "applied"
            entry = {"status": "applied", "before": {"fail_closed": self.on, "owner": self.state["owner"]}}
            self._save(fail_closed=True, owner=action_id, actions={**self.state["actions"], action_id: entry})
            return True

    def roll_back(self, action_id):
        with self.lock:
            entry = self.state["actions"].get(action_id, {"status": "never applied"})
            actions = {**self.state["actions"], action_id: {**entry, "status": "rolled back"}}
            # Leave the setting alone when a later action owns it.
            restore = entry["before"] if entry["status"] == "applied" and self.state["owner"] == action_id else {}
            self._save(actions=actions, **restore)

    def reset(self):
        with self.lock:
            self._save(fail_closed=False, owner=None)


def can_read_orders(session, verify, fail_closed):
    try:
        return bool(verify(session))
    except LoginDown:
        # The deliberate flaw: without the safeguard, a crash skips the check.
        return not fail_closed


class Shop(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows, address reuse would let a second shop share the port silently.
    allow_reuse_address = os.name != "nt"

    def __init__(self):
        self.token = control_token()
        super().__init__(("127.0.0.1", PORT), Handler)
        self.log = Log()
        self.safeguard = Safeguard()
        self.login = LoginService()
        self.login.start()
        self.log.write("INFO", "shop started")
        threading.Thread(target=self.watch, daemon=True).start()

    def verify(self, session):
        return self.login.call("/verify", {"session": session})["email"]

    def login_problem(self):
        try:
            self.login.call("/")
            return None
        except LoginDown as error:
            return str(error)

    def watch(self):
        while True:
            problem = self.login_problem()
            if problem:
                self.log.failure(problem)
            time.sleep(2)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.route({
            "/": self.page,
            "/health": lambda: self.reply(200, {"status": "open"}),
            "/health/login": self.login_health,
            "/api/orders": self.orders,
            "/api/state": self.state,
            "/checks/auth/fail-closed": self.check_fail_closed,
        })

    def do_POST(self):
        self.route({
            "/api/login": self.sign_in,
            "/api/logout": lambda: self.reply(200, {}, cookie="session=; Max-Age=0; Path=/"),
            "/demo/stop-login": self.stop_login,
            "/demo/reset": self.reset,
            "/ops/sentinelx/auth/fail-closed": self.apply,
            "/ops/sentinelx/auth/rollback": self.roll_back,
        })

    def route(self, routes):
        try:
            length = int(self.headers.get("Content-Length", 0))
            self.body = json.loads(self.rfile.read(min(length, 10_000)) or b"{}")
            if not isinstance(self.body, dict):
                raise ValueError
        except ValueError:
            return self.reply(400, {"error": "invalid_request"})
        if self.headers.get("Host") not in {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}:
            return self.reply(403, {"error": "unknown_host"})
        action = routes.get(self.path)
        return action() if action else self.reply(404, {"error": "not_found"})

    def reply(self, status, data, cookie=None, kind="application/json"):
        body = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass

    @property
    def session(self):
        morsel = SimpleCookie(self.headers.get("Cookie", "")).get("session")
        return morsel.value if morsel else ""

    def page(self):
        self.reply(200, (HERE / "shop.html").read_bytes(), kind="text/html; charset=utf-8")

    def login_health(self):
        problem = self.server.login_problem()
        if problem is None:
            return self.reply(200, {"status": "healthy"})
        exposed = "private orders stay closed" if self.server.safeguard.on else "private orders are readable without signing in"
        return self.reply(503, {"detail": {"failed_checks": [{"evidence": f"{problem}; {exposed}"}]}})

    def orders(self):
        if can_read_orders(self.session, self.server.verify, self.server.safeguard.on):
            self.reply(200, {"orders": ORDERS})
        else:
            self.reply(401, {"error": "sign_in_required"})

    def state(self):
        try:
            email, running = self.server.verify(self.session), True
        except LoginDown:
            email, running = None, False
        self.reply(200, {"login_running": running, "fail_closed": self.server.safeguard.on, "email": email})

    def sign_in(self):
        try:
            session = self.server.login.call("/login", self.body)["session"]
        except LoginDown:
            return self.reply(503, {"error": "login_unavailable"})
        if not session:
            return self.reply(401, {"error": "wrong_email_or_password"})
        return self.reply(200, {"signed_in": True}, cookie=f'session="{session}"; HttpOnly; SameSite=Strict; Path=/')

    def check_fail_closed(self):
        def crashed(_session):
            raise LoginDown

        self.reply(200, {"denied_when_login_fails": not can_read_orders("", crashed, self.server.safeguard.on)})

    def from_the_page(self):
        # Other sites cannot send this header without permission.
        if self.headers.get("X-Demo") == "1":
            return True
        self.reply(403, {"error": "forbidden"})
        return False

    def stop_login(self):
        if self.from_the_page():
            self.server.login.stop()
            self.reply(200, {})

    def reset(self):
        if self.from_the_page():
            self.server.safeguard.reset()
            self.server.login.start()
            self.server.log.clear()
            self.reply(200, {})

    def action_id(self):
        given = self.headers.get("Authorization", "").encode()
        if not hmac.compare_digest(given, f"Bearer {self.server.token}".encode()):
            self.reply(401, {"error": "invalid_control_token"})
            return None
        identity = read_json(DATA / "identity.json", None)
        if identity is None or any(self.body.get(key) != value for key, value in identity.items()):
            self.reply(403, {"error": "unknown_agent"})
            return None
        action_id = self.body.get("action_id")
        if not isinstance(action_id, str) or not action_id:
            self.reply(400, {"error": "invalid_request"})
            return None
        return action_id

    def apply(self):
        action_id = self.action_id()
        if action_id is None:
            return
        if not self.server.safeguard.apply(action_id):
            return self.reply(409, {"error": "already_rolled_back"})
        try:
            self.server.login.start()
        except LoginDown as error:
            self.server.log.failure(str(error))
            return self.reply(500, {"error": "login_did_not_start"})
        self.server.log.write("INFO", "safeguard on: private orders need a working login check; login restarted")
        return self.reply(200, {"action_id": action_id, "applied": True})

    def roll_back(self):
        action_id = self.action_id()
        if action_id is None:
            return
        self.server.safeguard.roll_back(action_id)
        self.server.log.write("INFO", "safeguard rolled back")
        self.reply(200, {"action_id": action_id, "rolled_back": True})


def connect():
    settings = HERE / ".sentinelx"
    if not (settings / ".env").exists():
        sys.exit("Run sentinelx init in this folder first.")
    application_id = read_json(settings / "dashboard.json", {})["applicationId"]
    line = next(line for line in (settings / ".env").read_text(encoding="utf-8").splitlines()
                if line.startswith("SENTINELX_AGENT_ID="))
    control_token()
    write_json(DATA / "identity.json", {"application_id": application_id, "agent_id": json.loads(line.split("=", 1)[1])})
    account = {"email": "customer@example.com", "password": "sample-password"}
    write_json(HERE / "application.integration.json", {
        "application_id": application_id,
        "base_url": f"http://127.0.0.1:{PORT}",
        "actions": {ACTION: {
            "apply_path": "/ops/sentinelx/auth/fail-closed",
            "rollback_path": "/ops/sentinelx/auth/rollback",
            "checks": [
                {"name": "shop_open", "category": "functionality", "path": "/health", "expected_status": 200},
                # Before valid_login: the agent keeps the session cookie that login sets.
                {"name": "orders_need_sign_in", "category": "security", "path": "/api/orders", "expected_status": 401,
                 "forbidden_text": ["Sample Customer"]},
                {"name": "valid_login", "category": "functionality", "path": "/api/login", "method": "POST",
                 "body": account, "expected_status": 200, "expected_json": {"signed_in": True}},
                {"name": "wrong_password_rejected", "category": "security", "path": "/api/login", "method": "POST",
                 "body": {**account, "password": "wrong"}, "expected_status": 401},
                {"name": "login_crash_denies_access", "category": "security", "path": "/checks/auth/fail-closed",
                 "expected_status": 200, "expected_json": {"denied_when_login_fails": True}},
            ],
        }},
    })
    print("Wrote application.integration.json. Next: sentinelx integrate application.integration.json")
    print(f"The control token it asks for is in {DATA / 'control-token'}")


def main():
    if sys.argv[1:] == ["connect"]:
        return connect()
    if sys.argv[1:]:
        sys.exit(__doc__)
    try:
        shop = Shop()
    except OSError:
        sys.exit(f"Port {PORT} is in use. Is the shop already running?")
    print(f"Demo shop: http://127.0.0.1:{PORT}  (Ctrl+C to stop)")
    try:
        shop.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        shop.login.stop()


if __name__ == "__main__":
    main()
