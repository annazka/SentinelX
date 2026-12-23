import json
import mimetypes
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / "backend" / ".env")
FILES = {"index.html", "app.js", "data.js", "live.js", "fleet.js", "x3d.js", "style.css", "favicon.svg"}


class DashboardHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.serve_file(include_body=True)

    def do_HEAD(self):
        self.serve_file(include_body=False)

    def serve_file(self, include_body):
        name = urlsplit(self.path).path.removeprefix("/") or "index.html"
        if name == "config.js":
            config = {
                "apiUrl": "http://127.0.0.1:8000",
                "supabaseUrl": os.environ["SUPABASE_URL"],
                "supabaseKey": os.environ["SUPABASE_PUBLISHABLE_KEY"],
            }
            payload = ("const CONFIG = " + json.dumps(config) + ";\n").encode()
        elif name in FILES:
            payload = (ROOT / name).read_bytes()
        else:
            self.send_error(404)
            return

        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if include_body:
            self.wfile.write(payload)


if __name__ == "__main__":
    for name in ("SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY"):
        if not os.environ.get(name):
            raise SystemExit(f"Missing {name} in backend/.env")
    print("Dashboard: http://127.0.0.1:5178", flush=True)
    ThreadingHTTPServer(("127.0.0.1", 5178), DashboardHandler).serve_forever()
