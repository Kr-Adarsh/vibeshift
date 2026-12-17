"""Minimal Spotify Personal Web API client. PKCE, no token files or redirects."""

import base64
import hashlib
import json
import secrets
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

BASE = "https://api.spotify.com/v1"
HOME = "http://127.0.0.1:8888"
CALLBACK = HOME + "/callback"
ACCOUNTS = "https://accounts.spotify.com"
READ = "playlist-read-private playlist-read-collaborative user-library-read user-follow-read"
SCOPES = {
    "source": READ + " user-top-read user-read-recently-played",
    "destination": READ
    + " playlist-modify-private playlist-modify-public user-library-modify user-follow-modify",
}


class Problem(Exception):
    """A message that is safe to present to the local user."""


class Direct(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def authorization(client, role):
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode()).digest()
    challenge = base64.urlsafe_b64encode(digest).decode().rstrip("=")
    url = (
        ACCOUNTS
        + "/authorize?"
        + urlencode(
            {
                "client_id": client,
                "response_type": "code",
                "redirect_uri": CALLBACK,
                "scope": SCOPES[role],
                "state": state,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "show_dialog": "true",
            }
        )
    )
    return state, verifier, url


def request(req):
    for attempt in range(3):
        try:
            with build_opener(Direct()).open(req, timeout=25) as res:
                data = res.read()
                return json.loads(data) if data else {}
        except HTTPError as exc:
            code = exc.code
            if code == 429:
                delay = exc.headers.get("Retry-After", "3")
                delay = int(delay) if delay.isdigit() else 3
                if b"QUOTA_EXCEEDED" in exc.read():
                    raise Problem(
                        "Spotify app quota exhausted. Wait for it to reset, then scan again."
                    )
                if delay > 20 or attempt == 2:
                    raise Problem(
                        f"Rate limited. Wait at least {delay} seconds before rescanning."
                    )
                time.sleep(delay + 1)
                continue
            if code >= 500 and req.get_method() == "GET" and attempt < 2:
                time.sleep(2**attempt)
                continue
            hint = {
                400: "Check the Client ID, callback address or selected items.",
                401: "Reconnect your accounts.",
                403: "Check User Management, app owner Premium and permissions.",
                404: "An item may be unavailable or private.",
            }.get(code, "Please scan again later.")
            raise Problem(
                f"Spotify returned {code} on {req.selector.split('?')[0]}. {hint}"
            ) from None
        except (OSError, ValueError):
            raise Problem(
                "Spotify couldn't be reached or returned an invalid response. Scan again before retrying."
            ) from None


class Spotify:
    def __init__(self, client, role, code, verifier):
        self.client, self.role = client, role
        self.token(
            grant_type="authorization_code",
            code=code,
            redirect_uri=CALLBACK,
            code_verifier=verifier,
        )
        self.me = self.get("/me")
        if not self.me.get("id"):
            raise Problem("Spotify didn't return a user ID. Try connecting again.")

    def token(self, **data):
        body = urlencode(dict(client_id=self.client, **data)).encode()
        result = request(Request(ACCOUNTS + "/api/token", data=body))
        self.access = result["access_token"]
        self.refresh = result.get("refresh_token", getattr(self, "refresh", None))
        self.expires = time.monotonic() + result.get("expires_in", 3600) - 60

    def call(self, method, path, body=None, **params):
        if method != "GET" and self.role != "destination":
            raise Problem("Source account is read-only.")
        if not path.startswith("/") or method not in ("GET", "PUT", "POST"):
            raise Problem("Invalid request.")
        if time.monotonic() >= self.expires:
            if not self.refresh:
                raise Problem("Session expired. Please reconnect.")
            self.token(grant_type="refresh_token", refresh_token=self.refresh)
        query = {k: v for k, v in params.items() if v is not None}
        url = BASE + path + ("?" + urlencode(query) if query else "")
        headers = {
            "Authorization": "Bearer " + self.access,
            "Content-Type": "application/json",
        }
        return request(
            Request(
                url,
                data=json.dumps(body).encode() if body is not None else None,
                method=method,
                headers=headers,
            )
        )

    def get(self, path, **params):
        return self.call("GET", path, **params)

    def next(self, page):
        url = page["next"]
        if not url.startswith(BASE + "/"):
            raise Problem("Unexpected Spotify pagination address.")
        return self.get(url[len(BASE) :])
