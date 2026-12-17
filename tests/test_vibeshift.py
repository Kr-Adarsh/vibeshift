"""All tests are local, including auth and HTTP behavior."""

import unittest
from io import BytesIO
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

from vibeshift.app import Session
from vibeshift.demo import Demo, track
from vibeshift.migration import Action, apply, available_name, scan
from vibeshift.source import playlist_tracks
from vibeshift.spotify import CALLBACK, Problem, Spotify


class TransferTest(unittest.TestCase):
    def setUp(self):
        self.src, self.dst = Demo("source"), Demo("destination")

    def plan(self):
        return scan(self.src, self.dst)

    def first_copy(self):
        return next(a for a in self.plan().actions if a.group == "owned")

    def test_scan_is_read_only_and_deduplicates(self):
        p = self.plan()
        self.assertEqual(len([a for a in p.actions if a.group == "likes"]), 6)
        self.assertEqual(p.skipped, 4)
        self.assertEqual(self.src.writes + self.dst.writes, [])

    def test_no_merge_by_name_and_preserve_repeats(self):
        a = self.first_copy()
        self.assertEqual(a.name, "Night drives (VibeShift)")
        original = self.dst.items["roaddestination"].copy()
        apply(self.dst, [a])
        self.assertEqual(original, self.dst.items["roaddestination"])
        self.assertEqual(self.dst.items["copy2"], self.src.items["roadsource"])
        self.assertEqual(len(set(self.dst.items["copy2"])), 5)

    def test_name_length(self):
        taken = {"a" * 100}
        one = available_name("A" * 101, taken)
        two = available_name("a" * 100, taken)
        self.assertEqual(len(two), 100)
        self.assertNotEqual(one.casefold(), two.casefold())

    def test_replay_is_empty(self):
        apply(self.dst, self.plan().actions)
        self.assertEqual(self.plan().actions, [])
        self.assertFalse(self.src.writes)

    def test_current_vibe(self):
        p = self.plan()
        mixes = [a for a in p.actions if a.group == "mix"]
        self.assertEqual(len(mixes), 4)
        self.assertEqual(len(mixes[1].uris), 6)
        before = self.dst.saved.copy()
        apply(self.dst, mixes)
        self.assertEqual(before, self.dst.saved)

    def test_skip_unavailable_and_local(self):
        with patch.object(
            self.src,
            "get",
            return_value={
                "items": [
                    None,
                    {"track": None},
                    {"item": {"uri": "spotify:episode:5"}},
                    {"is_local": True, "item": track(1)},
                    {"track": track(2)},
                    {"item": track(3)},
                ]
            },
        ):
            self.assertEqual(
                playlist_tracks(self.src, "id"),
                (["spotify:track:2", "spotify:track:3"], 1, 3),
            )

    def test_long_playlist_interrupted_after_accepted_batch(self):
        self.src.items["roadsource"] = [track(n)["uri"] for n in range(221)]
        call = self.dst.call

        def interrupt(*args, **kwargs):
            data = call(*args, **kwargs)
            if args[1].endswith("/items"):
                raise Problem("uncertain write")
            return data

        with (
            patch.object(self.dst, "call", side_effect=interrupt),
            self.assertRaises(Problem),
        ):
            apply(self.dst, [self.first_copy()])
        a = self.first_copy()
        self.assertEqual(a.offset, 100)
        apply(self.dst, [a])
        self.assertEqual(self.dst.items["copy2"], self.src.items["roadsource"])
        self.assertEqual(len(self.dst.lists), 3)

    def test_edit_after_preview(self):
        apply(self.dst, [self.first_copy()])
        self.dst.items["copy2"].pop()
        a = self.first_copy()
        self.dst.items["copy2"].append("spotify:track:1444")
        before = len(self.dst.writes)
        with self.assertRaises(Problem):
            apply(self.dst, [a])
        self.assertEqual(before, len(self.dst.writes))
        self.assertTrue(any("untouched" in msg for msg in self.plan().notes))

    def test_library_batches_and_mid_scan_save(self):
        items = [Action("likes", str(i), [track(i)["uri"]]) for i in range(40, 125)]
        self.dst.saved.add(track(40)["uri"])
        report = []
        apply(self.dst, items, record=report.append)
        self.assertEqual([r["count"] for r in report], [39, 40, 5])

    def test_wrong_account(self):
        self.src.me["account_id"] = self.dst.me["account_id"] = "identical"
        with self.assertRaises(Problem):
            self.plan()

    def test_bad_selection(self):
        p = self.plan()
        key = p.actions[0].key
        for bad in [[], [key, key], ["unrecognized"]]:
            with self.assertRaises(Problem):
                p.select(bad)

    def test_stale_plan(self):
        s = Session()
        s.command("/demo", {})
        s.plan = self.plan()
        with self.assertRaises(Problem):
            s.command(
                "/apply",
                {
                    "plan": "old",
                    "to": self.dst.me["id"],
                    "keys": [s.plan.actions[0].key],
                },
            )

    def test_oauth_callback_and_state(self):
        s = Session()
        login = s.connect({"client": "a" * 32, "role": "source"})
        params = parse_qs(urlsplit(login["url"]).query)
        self.assertEqual(params["redirect_uri"], [CALLBACK])
        self.assertNotIn("modify", params["scope"][0])
        self.assertEqual(params["code_challenge_method"], ["S256"])
        with self.assertRaises(Problem):
            s.callback({"state": ["bad"]})
        with patch("vibeshift.app.Spotify", return_value=self.src):
            s.callback({"state": params["state"], "code": ["x"]})
            with self.assertRaises(Problem):
                s.callback({"state": params["state"], "code": ["x"]})
        self.assertEqual(s.accounts["source"], self.src)

    def test_source_cannot_write_and_untrusted_next_rejected(self):
        api = Spotify.__new__(Spotify)
        api.role = "source"
        with self.assertRaises(Problem):
            api.call("POST", "/me/playlists", {})
        with self.assertRaises(Problem):
            api.next({"next": "https://example.com/"})

    def test_retry_limits(self):
        api = Spotify.__new__(Spotify)
        api.role = "destination"
        api.expires = float("inf")
        api.access = "dummy"
        with patch("vibeshift.spotify.build_opener") as opener:
            request = opener.return_value.open
            request.side_effect = HTTPError("url", 503, "temporary", {}, BytesIO(b""))
            with self.assertRaises(Problem):
                api.call("POST", "/me/playlists", {})
            self.assertEqual(request.call_count, 1)
            request.side_effect = HTTPError(
                "url", 429, "quota", {}, BytesIO(b"QUOTA_EXCEEDED")
            )
            with self.assertRaisesRegex(Problem, "quota"):
                api.get("/me")
            self.assertEqual(request.call_count, 2)


if __name__ == "__main__":
    unittest.main()
