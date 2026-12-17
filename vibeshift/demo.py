"""In-memory Spotify fixture used by both the interactive demo and tests."""

from .spotify import Problem

TITLES = [
    "After Hours",
    "Paper Skies",
    "Gulabi Shaam",
    "Night Bus",
    "Pink City",
    "Sunlit",
    "City Lights",
    "Slow Motion",
    "High Tide",
    "Gravity",
    "Last Train",
    "Park Avenue",
    "randoms"
]


def track(n):
    return {
        "uri": f"spotify:track:{n}",
        "name": TITLES[n % len(TITLES)],
        "type": "track",
        "artists": [{"name": ["Ira", "Nila", "Marlin", "West End"][n % 4]}],
    }


class Demo:
    def __init__(self, role):
        self.role = role
        src = role == "source"
        self.me = {
            "id": "demo-" + role,
            "display_name": "Adarsh" if src else "Adarsh · Premium",
        }
        self.lists, self.items, self.saved, self.writes = {}, {}, set(), []
        self.add("road" + role, "Night drives", [0, 1, 2, 2, 3, 4] if src else [6, 7])
        self.add("lofi" + role, "Study loops", [5, 6])
        if src:
            self.add("rain", "Monsoon", [7, 8, 9, 10, 11])
        self.saved.update(track(i)["uri"] for i in (range(9) if src else range(3)))
        if src:
            self.saved.update(
                [
                    "spotify:playlist:public1",
                    "spotify:album:album1",
                    "spotify:artist:artist1",
                ]
            )

    def add(self, pid, name, nums, description=""):
        self.lists[pid] = {
            "id": pid,
            "name": name,
            "owner": {"id": self.me["id"]},
            "description": description,
            "public": False,
            "collaborative": False,
        }
        self.items[pid] = [track(i)["uri"] for i in nums]

    def get(self, path, **params):
        if path == "/me":
            return self.me
        if path == "/me/library/contains":
            return [u in self.saved for u in params["uris"].split(",")]
        if path.startswith("/playlists/"):
            pid = path.split("/")[2]
            if path.endswith("/items"):
                return {"items": [{"item": {"uri": u}} for u in self.items[pid]]}
            return self.lists[pid]

        def ids(kind):
            return sorted(
                u.split(":")[2]
                for u in self.saved
                if u.startswith("spotify:" + kind + ":")
            )

        if path == "/me/playlists":
            return {
                "items": list(self.lists.values())
                + [
                    {"id": i, "name": "Indie radio", "owner": {"id": "radio"}}
                    for i in ids("playlist")
                ]
            }
        if path == "/me/tracks":
            return {
                "items": [
                    {"track": track(int(i)), "added_at": f"2026-11-{int(i) + 1:02d}"}
                    for i in ids("track")
                ]
            }
        if path == "/me/albums":
            return {
                "items": [
                    {"album": {"id": i, "name": "Half Past June"}} for i in ids("album")
                ]
            }
        if path == "/me/following":
            return {
                "artists": {"items": [{"id": i, "name": "Nila"} for i in ids("artist")]}
            }
        if path == "/me/top/artists":
            return {
                "items": [
                    {"id": "artist1", "name": "Nila"},
                    {"id": "artist2", "name": "Marlin"},
                ]
            }
        if path == "/me/top/tracks":
            return {
                "items": [
                    track(i)
                    for i in range(8 if params["time_range"] == "short_term" else 12)
                ]
            }
        if path == "/me/player/recently-played":
            return {"items": [{"track": track(i)} for i in [7, 2, 0, 7, 3, 8, 11]]}
        raise AssertionError(path)

    def call(self, method, path, body=None, **params):
        if self.role != "destination":
            raise Problem("Source account is read-only.")
        self.writes.append((method, path))
        if path == "/me/playlists" and method == "POST":
            pid = "copy" + str(len(self.lists))
            self.add(pid, body["name"], [], body["description"])
            return self.lists[pid]
        if path.endswith("/items") and method == "POST":
            self.items[path.split("/")[2]].extend(body["uris"])
        elif path == "/me/library" and method == "PUT":
            self.saved.update(params["uris"].split(","))
        else:
            raise AssertionError(path)
