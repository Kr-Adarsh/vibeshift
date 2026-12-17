# VibeShift

A personal, local transfer tool for two Spotify accounts. **Try demo** opens the offline demo at `/demo` within your private local session. The sample library includes two different playlists named Night drives, intentional repeats and some shared likes.

Browser Back returns to the home page; Forward resumes the demo. Demo data and real Spotify connections stay in separate sessions, so trying or exiting the demo leaves your real connection intact.

![VibeShift home page](docs/homepage.png)

## Run on Ubuntu, macOS or Windows

Extract the archive. From inside the VibeShift directory, run `python3 app.py` with Python 3.10 or later. On Windows use `py app.py`. No pip installs, API keys for third-party services or server deployment are needed.

The app opens your browser. If it doesn't, use the full private URL printed in your terminal. Keep that URL private. For a manual launch, use `python3 app.py --no-browser`. Port 8888 must be free.

**Downloaded a ZIP or already cloned the repo?** Extract the ZIP if needed, then open a terminal in the folder containing `app.py` and paste:

Ubuntu / macOS:

```bash
python3 app.py
```

Windows (PowerShell):

```powershell
py app.py
```

**Want to clone and run in one go?** Open a terminal where you want the project and paste:

Ubuntu / macOS:

```bash
git clone https://github.com/Kr-Adarsh/vibeshift.git && cd vibeshift && python3 app.py
```

Windows (PowerShell):

```powershell
git clone https://github.com/Kr-Adarsh/vibeshift.git
cd vibeshift
py app.py
```

## Connect two real accounts

1. On the account with Premium, open the [Developer Dashboard](https://developer.spotify.com/dashboard). Create a Personal app and select Web API. Register exactly `http://127.0.0.1:8888/callback` as its redirect URI. Use the IP address exactly as shown.
2. Under User Management, add the other account using its Spotify email address. Copy the Client ID from the app settings into VibeShift. Never enter a Client Secret or password into VibeShift.
3. Choose **Connect source**. Sign in on Spotify with the account that has your current taste. Check the displayed ID. Return to the original tab.
4. Choose **Connect destination**, then **Copy login link**. Open that link in a private window on the same computer and authorize the account that should receive the music. Return to the original tab. Links expire in ten minutes. Each new login link cancels the previous one.
5. Choose **Preview transfer**. Check both IDs, the proposed copies and any warnings. Nothing is written by the scan. Use **Clear** and select a single playlist for a small first test. After a successful transfer, scan again to select more.
6. **Review transfer** shows counts and the destination. Only **Confirm transfer** starts writes. Do not edit either library during the transfer. Keep the Python process running. The results include links to verified playlist copies.
7. Click **Disconnect** and press Ctrl+C in the terminal when finished. To revoke the authorization on Spotify, use [Manage apps](https://www.spotify.com/account/apps/) on both accounts.

## Choose your music

- **Current vibe** selects up to four private snapshots. My Current Vibe uses up to 50 top tracks over roughly four weeks. Recently Played takes unique songs from up to 50 recent plays. My Rotation uses up to 50 top tracks over roughly six months. Current Favourites uses up to 50 latest eligible likes. You can expand track lists before copying.
- **Full library** selects missing owned music playlists, followed playlists, liked songs, saved albums and followed artists. It replaces the previous selection. Tick the current vibe group as well if you want both.
- The optional **Other top artists** group lets you follow top artists you don't already follow. Select these explicitly. In Followed artists, recent favourites are marked. Following an existing playlist keeps a link to the original, which may change or become inaccessible.
- Personalization and history stay with each account. The app never starts playback. Use your new playlists normally. On the receiving account you can manually exclude outdated music from your taste profile.

## Duplicates, privacy and recovery

- The source has read-only scopes. The destination grants library, follow and playlist access. Saving a followed playlist requires Spotify's public playlist scope. Newly created playlists are always private. The app has no delete, wipe, unfollow, rename or overwrite operation.
- Saved items are compared by URI or ID. Different releases with distinct Spotify IDs stay separate. Likes and albums are submitted oldest first in batches. Spotify controls final ordering and timestamps. Original save dates cannot be imported by this tool.
- Matching playlist names alone never trigger a merge. Exact same-name, same-sequence copies are skipped. Different contents get a separate name. Intentional repeats in owned playlists are preserved. Local files, missing tracks, non-music items and empty playlists are skipped. Cover art, collaboration settings and folder structure are not copied. A short marker is added to descriptions and long descriptions are truncated.
- A transfer can be partial. There is no automatic undo. A timeout may occur after Spotify accepts a request. Wait until the changes are visible, then rescan. A marked private copy can resume if its tracks still match the start of the same source snapshot. Review any **Resume** row carefully. An edited copy with a different sequence is left alone. Removing the marker, renaming copies or changing the source can lead to a separate new copy. This is a snapshot tool, not continuous sync.
- If a track is unavailable or Spotify substitutes a regional version, exact verification can fail. Review that playlist before trying again. On quota errors wait for Spotify to reset the quota. For a 403 check the app owner's Premium status, the allowlist and Spotify permissions. If sign-in returns to the wrong account, disconnect and use separate browser profiles.
- This is a single-user tool for a trusted computer. It binds to the IPv4 loopback address. The local process keeps Spotify tokens and scans in memory. The browser stores a session key for the tab. Do not expose the port to the internet. The demo uses only synthetic account data.

## Project layout

```text
app.py                 Start the app
vibeshift/             Local server, Spotify client, transfer logic and demo data
static/                HTML, CSS and JavaScript
  assets/guide/        Cropped guide screenshots with personal details obscured
tests/                 Offline tests
docs/                  Guide image editing notes
```

Run `python3 -m unittest -v` from this folder. Tests use fixtures and mocked responses. Live sign-in and real Spotify writes require your own app registration and authorization.

Optional browser regression checks: run `node tests/browser_navigation.cjs` in an environment with Playwright and its Chromium browser installed. Set `CHROMIUM_PATH` to use an existing Chrome or Chromium executable. These checks use local fixtures for Spotify sign-in and transfers.

## Special Thanks:

Adapted from [janekstankov/spotify-migration v1.0.1](https://github.com/janekstankov/spotify-migration/tree/db274b6a420c1f230252254cbbbf8875eff6f723), copyright 2026 Filip Magiela, MIT. The included LICENSE retains the upstream notice. This version adapts the account scanner and ID-based comparison, replaces the CLI and write layer, and omits destructive cleanup. It uses Python's standard library, Spotify OAuth PKCE and the [Personal Web API](https://developer.spotify.com/personal/documentation/web-api/reference).

## Author:

it's works nice, feel free to edit or fork as you see fit..
