"""Run with python3 app.py. Real and demo sessions stay separate and in memory."""

import json
import re
import secrets
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .demo import Demo
from .migration import apply, check_accounts, scan
from .spotify import HOME, Problem, Spotify, authorization

STATIC = Path(__file__).resolve().parent.parent / "static"
KEY = secrets.token_urlsafe(32)
LOCK = threading.RLock()
ROLES = ("source", "destination")


def message(exc):
    if isinstance(exc, Problem):
        return str(exc)
    return f"Unexpected response ({type(exc).__name__}). Please rescan and check the account permissions."


class Session:
    def __init__(self):
        self.accounts = {}
        self.pending = {}
        self.client = ""
        self.demo = False
        self.plan = None
        self.report = []
        self.phase = "connect"
        self.progress = self.error = ""

    def status(self):
        public = {
            k: {"name": v.me.get("display_name") or v.me["id"], "id": v.me["id"]}
            for k, v in self.accounts.items()
        }
        return {
            "accounts": public,
            "demo": self.demo,
            "phase": self.phase,
            "progress": self.progress,
            "error": self.error,
            "report": list(self.report),
            "client": self.client,
            "pending_role": next(
                (role for role, _, expires in self.pending.values()
                 if expires > time.monotonic()),
                None,
            ),
        }

    def connect(self, data):
        role, client = data["role"], data["client"].strip()
        if (
            self.demo
            or role not in ROLES
            or not re.fullmatch("[a-zA-Z0-9]{32}", client)
        ):
            raise Problem("Enter your 32-character Spotify Client ID.")
        if self.client and client != self.client:
            raise Problem("Reset the session before changing apps.")
        self.client = client
        state, verifier, url = authorization(client, role)
        self.pending = {state: (role, verifier, time.monotonic() + 600)}
        self.error = ""
        return {"url": url}

    def callback(self, params):
        state = params.get("state", [""])[0]
        pending = self.pending.pop(state, None)
        if not pending:
            raise Problem(
                "Invalid or expired login. Return to VibeShift and try again."
            )
        role, verifier, expires = pending
        try:
            if expires < time.monotonic() or not params.get("code"):
                raise Problem("Login cancelled or expired. Try again.")
            api = Spotify(self.client, role, params["code"][0], verifier)
            for other, account in self.accounts.items():
                if role != other:
                    check_accounts(api.me, account.me)
            self.accounts[role] = api
            self.plan = None
            self.phase = "connect"
            self.error = ""
        except Exception as exc:  # noqa: BLE001 - redact details at the UI boundary
            self.error = message(exc)
            raise Problem(self.error) from None

    def job(self, selected):
        def progress(msg):
            with LOCK:
                self.progress = msg

        def record(item):
            with LOCK:
                self.report.append(item)

        try:
            src, dst = (self.accounts[r] for r in ROLES)
            check_accounts(src.me, dst.me)
            if selected is None:
                result = scan(src, dst, progress)
                with LOCK:
                    self.plan, self.phase = result, "preview"
            else:
                apply(dst, selected, progress, record)
                with LOCK:
                    self.phase = "done"
        except Exception as exc:  # noqa: BLE001 - redact details at the UI boundary
            with LOCK:
                self.phase = "failed"
                self.error = message(exc)
                if selected is not None:
                    self.error += " Some changes may already be saved. Check Spotify and rescan before trying again."

    def command(self, path, data):
        if path == "/status":
            return self.status()
        if self.phase in ("scanning", "copying"):
            raise Problem("Wait for the current operation to finish.")
        if path == "/reset":
            self.__init__()
        elif path == "/demo" and not self.accounts and not self.client:
            self.__init__()
            self.demo = True
            self.accounts = {r: Demo(r) for r in ROLES}
        elif path == "/login":
            return self.connect(data)
        elif path == "/plan" and self.plan:
            return self.plan.public()
        elif path in ("/scan", "/apply") and len(self.accounts) == 2:
            selected = None
            if path == "/apply":
                if (
                    not self.plan
                    or data.get("plan") != self.plan.key
                    or data.get("to") != self.accounts["destination"].me["id"]
                ):
                    raise Problem("Preview expired. Please scan again.")
                selected = self.plan.select(data["keys"])
            self.plan = None
            self.pending.clear()
            self.report = []
            self.error = ""
            self.phase = "copying" if selected else "scanning"
            self.progress = "Connecting"
            threading.Thread(target=self.job, args=(selected,), daemon=True).start()
        else:
            raise Problem("Session changed. Reload and try again.")
        return self.status()


session = Session()
demo_session = Session()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Never log authorization codes.

    def reply(self, body, kind="application/json", code=200):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'self'; script-src 'self'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def valid_host(self):
        return self.headers.get("Host") == HOME.split("//")[1]

    def do_GET(self):
        if not self.valid_host():
            return self.reply({}, code=403)
        url = urlsplit(self.path)
        if url.path == "/callback":
            import html

            try:
                with LOCK:
                    session.callback(parse_qs(url.query))
                msg = "Connected. Close this tab and go back to VibeShift."
            except Problem as exc:
                msg = str(exc)
            return self.reply(
                (
                    "<!doctype html><meta charset=utf-8><title>VibeShift</title><link rel=stylesheet href=/style.css><main><h1>VibeShift</h1><p>"
                    + html.escape(msg)
                    + "</p></main>"
                ).encode(),
                "text/html",
            )
        assets = {
            "/": ("index.html", "text/html"),
            "/demo": ("index.html", "text/html"),
            "/demo/": ("index.html", "text/html"),
            "/style.css": ("style.css", "text/css"),
            "/ui.js": ("ui.js", "text/javascript"),
        }
        # Keep the static file allowlist explicit.
        for name in (
            "create-app", "add-user", "client-id", "home", "transfer",
            "connected", "if-you-get-this-error",
        ):
            file = f"assets/guide/{name}.png"
            assets["/" + file] = (file, "image/png")
        if url.path in assets:
            file, kind = assets[url.path]
            return self.reply((STATIC / file).read_bytes(), kind)
        self.reply({}, code=404)

    def do_POST(self):
        if (
            not self.valid_host()
            or self.headers.get("Origin") != HOME
            or self.headers.get("X-Session") != KEY
        ):
            return self.reply(
                {"error": "Open the full link printed in your terminal."}, code=403
            )
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 10_000_000:
                raise Problem("Request too large.")
            data = json.loads(self.rfile.read(length))
            demo_request = self.path.startswith("/demo/")
            path = self.path[len("/demo"):] if demo_request else self.path
            if (demo_request and path == "/login") or (
                not demo_request and path == "/demo"
            ):
                raise Problem("Use the demo page for demo actions and the home page for Spotify connections.")
            with LOCK:
                target = demo_session if demo_request else session
                if demo_request and path == "/demo":
                    # Starting the demo is atomic and safe to repeat across tabs.
                    if not target.demo:
                        target.command("/demo", data)
                        target.command("/scan", {})
                    result = target.status()
                else:
                    result = target.command(path, data)
            self.reply(result)
        except Exception as exc:  # noqa: BLE001 - redact details at the UI boundary
            self.reply({"error": message(exc)}, code=400)


def main():
    try:
        server = ThreadingHTTPServer(("127.0.0.1", 8888), Handler)
    except OSError:
        sys.exit("Port 8888 is busy. Close the other local server and try again.")
    url = HOME + "/#" + KEY
    print("Open this private link on this computer only:", url, flush=True)
    if "--no-browser" not in sys.argv:
        threading.Timer(0.3, webbrowser.open, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()


if __name__ == "__main__":
    main()
