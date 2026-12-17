# Adapted from spotify-migration v1.0.1, Filip Magiela (MIT). See LICENSE.
"""Read-only account scanner used for both source and destination snapshots.

Produces an AccountSnapshot with everything the migration logic needs:
owned playlists (with tracks in their playlist order), followed playlists,
liked tracks (sorted by added_at ASC), followed artists, saved albums
(sorted by added_at ASC). Local tracks and tombstoned tracks are skipped.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any


@dataclass
class OwnedPlaylist:
    id: str
    name: str
    description: str
    public: bool
    collaborative: bool
    snapshot_id: str
    track_uris: list[str] = field(default_factory=list)
    skipped_local: int = 0
    skipped_none: int = 0


@dataclass
class FollowedPlaylist:
    id: str
    name: str
    owner_id: str


@dataclass
class LikedTrack:
    uri: str
    name: str
    added_at: str


@dataclass
class FollowedArtist:
    id: str
    name: str


@dataclass
class SavedAlbum:
    id: str
    name: str
    added_at: str


@dataclass
class AccountSnapshot:
    me: dict
    owned_playlists: list[OwnedPlaylist]
    followed_playlists: list[FollowedPlaylist]
    liked_tracks: list[LikedTrack]
    followed_artists: list[FollowedArtist]
    saved_albums: list[SavedAlbum]
    skipped_likes: int = 0

    @property
    def counts(self) -> dict[str, int]:
        return {
            "playlists_total": len(self.owned_playlists) + len(self.followed_playlists),
            "playlists_owned": len(self.owned_playlists),
            "playlists_followed": len(self.followed_playlists),
            "liked_tracks": len(self.liked_tracks),
            "followed_artists": len(self.followed_artists),
            "saved_albums": len(self.saved_albums),
        }


def _paginate(sp, first_page):
    items = []
    page = first_page
    seen = set()
    while True:
        items.extend(page["items"])
        url = page.get("next")
        if not url:
            if page.get("total", len(items)) > len(items):
                raise ValueError("Incomplete Spotify page")
            return items
        if url in seen:
            raise ValueError("Repeated Spotify page")
        seen.add(url)
        page = sp.next(page)


def valid_track(track):
    return bool(
        track
        and not track.get("is_local")
        and re.fullmatch(r"spotify:track:[a-zA-Z0-9]+", track.get("uri") or "")
    )


def playlist_tracks(sp, playlist_id):
    page = sp.get(f"/playlists/{playlist_id}/items", limit=50)
    uris, local, missing = [], 0, 0
    for row in _paginate(sp, page):
        row = row or {}
        track = row.get("item", row.get("track")) or {}
        if row.get("is_local") or track.get("is_local"):
            local += 1
        elif not valid_track(track):
            missing += 1
        else:
            uris.append(track["uri"])
    return uris, local, missing


def fill(sp, pl):
    pl.track_uris, pl.skipped_local, pl.skipped_none = playlist_tracks(sp, pl.id)


def scan_account(
    sp: Any,
    *,
    fetch_playlist_items: bool = True,
    progress_callback: Any = None,
) -> AccountSnapshot:
    """Scan the account and return a full snapshot.

    When `fetch_playlist_items` is False, owned playlists will have empty
    `track_uris` – useful for a fast initial summary before cleanup.

    `progress_callback(stage: str, done: int, total: int | None)` is invoked at
    stage boundaries so the caller can render progress if desired.
    """

    def notify(stage: str, done: int, total: int | None = None) -> None:
        if progress_callback:
            progress_callback(stage, done, total)

    me = sp.get("/me")
    my_id = me["id"]

    # Playlists – classify as owned (by the current user) vs followed.
    notify("playlists", 0, None)
    first_playlists = sp.get("/me/playlists", limit=50)
    all_playlists = _paginate(sp, first_playlists)

    owned: list[OwnedPlaylist] = []
    followed: list[FollowedPlaylist] = []
    for raw in all_playlists:
        if raw is None:
            continue
        owner_id = (raw.get("owner") or {}).get("id")
        if owner_id == my_id:
            owned.append(
                OwnedPlaylist(
                    id=raw["id"],
                    name=raw.get("name") or "",
                    description=raw.get("description") or "",
                    public=bool(raw.get("public")),
                    collaborative=bool(raw.get("collaborative")),
                    snapshot_id=raw.get("snapshot_id") or "",
                )
            )
        else:
            followed.append(
                FollowedPlaylist(
                    id=raw["id"],
                    name=raw.get("name") or "",
                    owner_id=owner_id or "",
                )
            )

    if fetch_playlist_items:
        for idx, pl in enumerate(owned, start=1):
            notify("playlist_items", idx, len(owned))
            fill(sp, pl)

    # Liked tracks – sort ascending by added_at so the oldest is first.
    notify("liked", 0, None)
    first_liked = sp.get("/me/tracks", limit=50)
    raw_liked = _paginate(sp, first_liked)
    liked: list[LikedTrack] = []
    for item in raw_liked:
        track = (item or {}).get("track") or {}
        if not valid_track(track):
            continue
        uri = track.get("uri")
        if not uri:
            continue
        liked.append(
            LikedTrack(
                uri=uri,
                name=track.get("name") or "",
                added_at=item.get("added_at") or "",
            )
        )
    liked.sort(key=lambda t: t.added_at)

    # Followed artists – cursor-based pagination via `after`.
    notify("artists", 0, None)
    artists: list[FollowedArtist] = []
    after: str | None = None
    seen = set()
    while True:
        if after in seen:
            raise ValueError("Repeated artist cursor")
        seen.add(after)
        resp = sp.get("/me/following", type="artist", limit=50, after=after)
        payload = resp.get("artists", {})
        for a in payload.get("items", []):
            artists.append(FollowedArtist(id=a["id"], name=a.get("name") or ""))
        cursors = payload.get("cursors") or {}
        after = cursors.get("after")
        if not after or not payload.get("next"):
            break

    # Saved albums – sort ascending by added_at.
    notify("albums", 0, None)
    first_albums = sp.get("/me/albums", limit=50)
    raw_albums = _paginate(sp, first_albums)
    albums: list[SavedAlbum] = []
    for item in raw_albums:
        album = (item or {}).get("album") or {}
        aid = album.get("id")
        if not aid:
            continue
        albums.append(
            SavedAlbum(
                id=aid,
                name=album.get("name") or "",
                added_at=item.get("added_at") or "",
            )
        )
    albums.sort(key=lambda a: a.added_at)

    return AccountSnapshot(
        me=me,
        owned_playlists=owned,
        followed_playlists=followed,
        liked_tracks=liked,
        followed_artists=artists,
        saved_albums=albums,
        skipped_likes=len(raw_liked) - len(liked),
    )
