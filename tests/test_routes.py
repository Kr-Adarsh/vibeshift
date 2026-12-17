"""Exercise HTTP session isolation without sockets or Spotify requests."""

import json
import unittest
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

from vibeshift import app


class RouteTest(unittest.TestCase):
    def setUp(self):
        self.real = app.Session()
        self.demo = app.Session()

    def post(self, path, data=None, authorized=True):
        body = json.dumps(data or {}).encode()
        response = {}

        def reply(body, kind="application/json", code=200):
            response.update(body=body, code=code)

        request = SimpleNamespace(
            path=path,
            headers={
                "Origin": app.HOME,
                "X-Session": app.KEY if authorized else "invalid",
                "Content-Length": str(len(body)),
            },
            rfile=BytesIO(body),
            valid_host=lambda: True,
            reply=reply,
        )
        with patch.object(app, "session", self.real), patch.object(
            app, "demo_session", self.demo
        ):
            app.Handler.do_POST(request)
        return response["code"], response["body"]

    def test_demo_start_is_atomic_and_keeps_real_login(self):
        self.real.connect({"client": "a" * 32, "role": "source"})
        pending = self.real.pending.copy()
        with patch.object(app.threading, "Thread") as worker:
            code, first = self.post("/demo/demo")
            repeat_code, repeat = self.post("/demo/demo")
        self.assertEqual((code, repeat_code), (200, 200))
        self.assertTrue(first["demo"])
        self.assertEqual(first["phase"], "scanning")
        self.assertEqual(repeat, first)
        worker.return_value.start.assert_called_once_with()
        self.assertEqual(self.real.client, "a" * 32)
        self.assertEqual(self.real.pending, pending)
        self.assertFalse(self.real.demo)

    def test_status_and_reset_stay_in_their_own_session(self):
        self.real.connect({"client": "a" * 32, "role": "source"})
        self.demo.command("/demo", {})
        self.assertFalse(self.post("/status")[1]["demo"])
        self.assertTrue(self.post("/demo/status")[1]["demo"])
        self.assertEqual(self.post("/demo/reset")[0], 200)
        self.assertFalse(self.demo.demo)
        self.assertEqual(self.real.client, "a" * 32)
        self.demo.command("/demo", {})
        self.assertEqual(self.post("/reset")[0], 200)
        self.assertEqual(self.real.client, "")
        self.assertTrue(self.demo.demo)

    def test_demo_cannot_start_real_auth_or_replace_real_session(self):
        for path in ("/demo/login", "/demo"):
            code, _ = self.post(path, {"client": "a" * 32, "role": "source"})
            self.assertEqual(code, 400)
        self.assertEqual(self.real.client, "")
        self.assertFalse(self.real.demo)
        self.assertFalse(self.demo.demo)

    def test_demo_requires_the_private_session_key(self):
        code, _ = self.post("/demo/demo", authorized=False)
        self.assertEqual(code, 403)
        self.assertFalse(self.demo.demo)

    def test_pending_login_survives_refresh_and_expires(self):
        self.real.connect({"client": "a" * 32, "role": "source"})
        self.assertEqual(self.post("/status")[1]["pending_role"], "source")
        expires = next(iter(self.real.pending.values()))[2]
        with patch.object(app.time, "monotonic", return_value=expires + 1):
            self.assertIsNone(self.post("/status")[1]["pending_role"])


if __name__ == "__main__":
    unittest.main()
