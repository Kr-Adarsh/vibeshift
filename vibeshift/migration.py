"""Add-only planner adapted from spotify-migration's destination.py and utils.py (MIT).
Playlist copies use content-bound receipts instead of name-based append.
"""

import hashlib
import secrets
from dataclasses import dataclass, field

from .source import fill, playlist_tracks, scan_account, valid_track
from .spotify import Problem


def chunks(seq, size):
    for i in range(0, len(seq), size):
        yield seq[i : i + size]


def identity(me):
    return me.get("account_id") or me["id"]


def check_accounts(a, b):
    if identity(a) == identity(b) or a["id"] == b["id"]:
        raise Problem(
            "Both logins are the same account. Open the second link in a private window."
        )


def available_name(name, taken):
    name = name.strip()[:100] or "Untitled playlist"
    candidate = name
    n = 1
    while candidate.casefold() in taken:
        tag = " (VibeShift)" if n == 1 else f" (VibeShift {n})"
        candidate = name[: 100 - len(tag)] + tag
        n += 1
    taken.add(candidate.casefold())
    return candidate


def receipt(owner, key, uris):
    raw = "\0".join([owner, key, *uris])
    return "[VibeShift " + hashlib.sha256(raw.encode()).hexdigest()[:24] + "]"


@dataclass
class Action:
    group: str
    name: str
    uris: list
    detail: str = ""
    marker: str = ""
    target: str = ""
    offset: int = 0
    key: str = field(default_factory=lambda: secrets.token_hex(10))
    songs: list = field(default_factory=list)
    description: str = ""

    def public(self):
        return {
            "key": self.key,
            "group": self.group,
            "name": self.name,
            "detail": self.detail,
            "count": len(self.uris) - self.offset,
            "songs": self.songs,
        }


@dataclass
class Plan:
    actions: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    skipped: int = 0
    key: str = field(default_factory=lambda: secrets.token_hex(16))

    def public(self):
        return {
            "key": self.key,
            "actions": [a.public() for a in self.actions],
            "notes": self.notes,
            "skipped": self.skipped,
        }

    def select(self, keys):
        set_keys = set(keys)
        selected = [a for a in self.actions if a.key in set_keys]
        if not selected or len(selected) != len(keys):
            raise Problem("Invalid selection. Scan again.")
        return selected


def scan(src, dst, progress=lambda msg: None):
    check_accounts(src.me, dst.me)

    def read(api, label):
        def notify(stage, i, n):
            progress(
                label + " · " + stage.replace("_", " ") + (f" {i}/{n}" if n else "")
            )

        snap = scan_account(
            api, fetch_playlist_items=api is src, progress_callback=notify
        )
        if identity(snap.me) != identity(api.me):
            raise Problem("Account changed. Disconnect and start over.")
        return snap

    source, dest = read(src, "Source"), read(dst, "Destination")
    plan = Plan()
    notes = plan.notes
    if source.skipped_likes:
        notes.append(f"Skipped {source.skipped_likes} local or unavailable likes.")

    seen = {t.uri for t in dest.liked_tracks}
    seen.update("spotify:artist:" + a.id for a in dest.followed_artists)
    seen.update("spotify:album:" + a.id for a in dest.saved_albums)
    seen.update(
        "spotify:playlist:" + p.id
        for p in dest.followed_playlists + dest.owned_playlists
    )

    def save(group, name, uri, detail=""):
        if uri in seen:
            plan.skipped += 1
        else:
            plan.actions.append(Action(group, name, [uri], detail))
            seen.add(uri)

    # Maintain the source's oldest-first ordering in API submissions.
    for t in source.liked_tracks:
        save("likes", t.name, t.uri, t.added_at[:10])
    for a in source.saved_albums:
        save("albums", a.name, "spotify:album:" + a.id)
    for a in source.followed_artists:
        save("artists", a.name, "spotify:artist:" + a.id)
    for p in source.followed_playlists:
        save("follows", p.name, "spotify:playlist:" + p.id, "Follow original")

    taken = {p.name.casefold() for p in dest.owned_playlists + dest.followed_playlists}
    loaded = set()

    def copy(group, key, name, uris, detail, songs=None, description=""):
        if not uris:
            notes.append(f"{name} has no eligible tracks. Skipped.")
            return
        mark = receipt(identity(source.me), key, uris)
        # Cross-account copies have different IDs. Only a marked private copy
        # whose current sequence is an exact prefix may be resumed.
        candidates = [p for p in dest.owned_playlists if p.description.startswith(mark)]
        if len(candidates) > 1:
            notes.append(f"{name} has multiple matching copies. Skipped for safety.")
            return
        for p in candidates or [
            p for p in dest.owned_playlists if p.name.casefold() == name.casefold()
        ]:
            if p.id not in loaded:
                progress("Comparing " + p.name)
                fill(dst, p)
                loaded.add(p.id)
            clean = not (p.skipped_local or p.skipped_none)
            if clean and p.track_uris == uris:
                plan.skipped += 1
                return
            if candidates:
                n = len(p.track_uris)
                if not clean or p.public or p.collaborative or p.track_uris != uris[:n]:
                    notes.append(f"Existing copy of {name} changed. Left untouched.")
                    return
                plan.actions.append(
                    Action(
                        group,
                        p.name,
                        uris,
                        f"Resume · {n} already copied",
                        mark,
                        p.id,
                        n,
                        songs=(songs or [])[n:],
                    )
                )
                return
        new = available_name(name, taken)
        if new != name:
            detail = "Separate copy · name taken"
        action = Action(group, new, uris, detail, mark, songs=songs or [])
        action.description = (mark + " " + description).strip()[:280]
        plan.actions.append(action)

    for p in source.owned_playlists:
        if p.skipped_local or p.skipped_none:
            notes.append(
                f"{p.name} · omitted {p.skipped_local} local and {p.skipped_none} unavailable or non-music items."
            )
        copy(
            "owned",
            "playlist:" + p.id,
            p.name,
            p.track_uris,
            "Private copy",
            description=p.description,
        )

    progress("Reading current rotation")

    def optional(path, **params):
        try:
            return src.get(path, limit=50, **params)["items"]
        except Problem as exc:
            notes.append("Could not load " + path + " " + str(exc))
            return []

    def mix(key, name, tracks, detail):
        unique = {}
        for t in tracks:
            if valid_track(t):
                artist = ", ".join(a["name"] for a in t.get("artists", []))
                unique.setdefault(
                    t["uri"],
                    t.get("name", "Track") + (" · " + artist if artist else ""),
                )
        copy("mix", key, name, list(unique), detail, list(unique.values()))

    mix(
        "short",
        "My Current Vibe",
        optional("/me/top/tracks", time_range="short_term"),
        "Top tracks · 4 weeks",
    )
    mix(
        "recent",
        "Recently Played",
        [r.get("track") for r in optional("/me/player/recently-played")],
        "Latest 50 plays · unique songs",
    )
    mix(
        "medium",
        "My Rotation",
        optional("/me/top/tracks", time_range="medium_term"),
        "Top tracks · 6 months",
    )
    mix(
        "liked",
        "Current Favourites",
        [vars(t) for t in reversed(source.liked_tracks[-50:])],
        "Latest 50 likes",
    )
    recent = {
        r["id"]: r["name"] for r in optional("/me/top/artists", time_range="short_term")
    }
    for a in plan.actions:
        if a.group == "artists" and a.uris[0].split(":")[-1] in recent:
            a.detail = "Top artist · 4 weeks"
    for aid, name in recent.items():
        if "spotify:artist:" + aid not in seen:
            save("top", name, "spotify:artist:" + aid, "New follow · top artist")
    return plan


def apply(dst, selected, progress=lambda msg: None, record=lambda item: None):
    if dst.role != "destination" or identity(dst.get("/me")) != identity(dst.me):
        raise Problem("Destination changed. Scan again.")
    for action in selected:
        if not action.marker:
            continue
        progress("Copying " + action.name)
        target = action.target
        if target:
            meta = dst.get("/playlists/" + target)
            if (
                meta["owner"]["id"] != dst.me["id"]
                or meta.get("public") is not False
                or meta.get("collaborative")
                or not (meta.get("description") or "").startswith(action.marker)
                or playlist_tracks(dst, target) != (action.uris[: action.offset], 0, 0)
            ):
                raise Problem("A playlist changed since preview. Scan again.")
        else:
            result = dst.call(
                "POST",
                "/me/playlists",
                {
                    "name": action.name,
                    "public": False,
                    "description": action.description,
                },
            )
            target = result["id"]
        for batch in chunks(action.uris[action.offset :], 100):
            dst.call("POST", f"/playlists/{target}/items", {"uris": batch})
        progress("Verifying " + action.name)
        if playlist_tracks(dst, target) != (action.uris, 0, 0):
            raise Problem(
                action.name + " could not be verified. Scan again and check the copy."
            )
        record(
            {
                "name": action.name,
                "group": action.group,
                "id": target,
                "count": len(action.uris) - action.offset,
            }
        )

    for group in ("likes", "albums", "artists", "top", "follows"):
        items = [a for a in selected if a.group == group]
        for i, batch in enumerate(chunks(items, 40)):
            progress(f"Saving {group} · {min((i + 1) * 40, len(items))}/{len(items)}")
            uris = ",".join(a.uris[0] for a in batch)
            before = dst.get("/me/library/contains", uris=uris)
            if len(before) != len(batch) or any(type(x) is not bool for x in before):
                raise Problem("Unexpected Spotify library response. Scan again.")
            missing = [a for a, exists in zip(batch, before) if not exists]
            if missing:
                dst.call(
                    "PUT", "/me/library", uris=",".join(a.uris[0] for a in missing)
                )
                after = dst.get("/me/library/contains", uris=uris)
                if after != [True] * len(batch):
                    raise Problem(f"Some {group} could not be verified. Scan again.")
                record({"group": group, "count": len(missing), "name": group})
