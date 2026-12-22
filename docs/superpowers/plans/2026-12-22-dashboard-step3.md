# Dashboard Step 3 (Spotify) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The night view shows what Spotify is playing, controls it, and starts a playlist on the PC or phone.

**Architecture:** `app/services/spotify.py` holds the token, reads state and sends controls. `GET /api/spotify` fetches on demand (no background job), so nothing is requested unless a screen is showing the panel. A script signs in once with PKCE.

**Tech Stack:** FastAPI, httpx (MockTransport in tests), plain JS, `node --test`. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-22-dashboard-step3-design.md`

## Global Constraints

- Settings: `SPOTIFY_CLIENT_ID` (blank means no panel), `SPOTIFY_PLAYLISTS` (optional, comma-separated links, URIs or ids). No client secret.
- Redirect `http://127.0.0.1:8888/callback`. Scopes `user-read-playback-state user-modify-playback-state playlist-read-private`.
- Token in `DATA_DIR/spotify.json`. Tokens never in logs, `/healthz`, responses or error text.
- Sign-in lasts 183 days; warn in the last 14.
- Screen refresh every 5 s on the night view, otherwise none.
- Existing passcode and `X-SmartPanel` rules apply. Feed text is set with `textContent`.

## Review Focus

1. Two requests at once when the access token has expired: one refresh only, and the rotated refresh token is kept.
2. The network drops during a token refresh: an error, never "signed out".
3. An ad, podcast or local file is playing (no track, album or art): the panel still works.
4. The token file is missing or damaged: "sign in" message, not a 500.
5. The chosen device has since closed Spotify: a plain "Open Spotify on your PC or phone".

---

### Task 1: Token and state

**Files:** Create `app/services/spotify.py`, `tests/test_spotify.py`. Modify `app/config.py`, `tests/conftest.py` (blank `SPOTIFY_CLIENT_ID`, `SPOTIFY_PLAYLISTS`).

**Interfaces (produces):**
- `class SignedOut(Exception)`
- `save_token(refresh_token: str, authorized_at: float) -> None`, `read_token() -> dict | None`
- `days_left(authorized_at: float, now: float) -> int`
- `async access_token(client) -> str` (lock; cached until 60 s before expiry; dropped when the stored refresh token differs)
- `async call(client, method, path, **kwargs) -> httpx.Response` (base `https://api.spotify.com/v1`; on 401 refresh once and retry)
- `async snapshot(client) -> dict`: `{"status": "ok"|"signed_out", "expires_in_days": int|None, "playing": bool, "track": {"title","artist","art","progress_ms","duration_ms"}|None, "device": {"id","name","volume": int|None}|None, "devices": [{"id","name","active"}], "playlists": [{"uri","name"}]}`
- Playlists: the first four of `/me/playlists`, or the configured ones via `/playlists/{id}` (one that fails is left out); cached 10 minutes.

- [ ] **Step 1: Failing tests** (`tests/test_spotify.py`)
  - `test_refresh_keeps_authorized_at_and_saves_rotated_token`
  - `test_concurrent_requests_refresh_once`
  - `test_invalid_grant_is_signed_out` (400 `{"error":"invalid_grant"}` → snapshot status `signed_out`, and no second token request)
  - `test_network_error_is_not_signed_out` (raises `httpx.ConnectError`)
  - `test_missing_or_damaged_token_file_is_signed_out`
  - `test_snapshot_playing`, `test_snapshot_nothing_playing` (204), `test_snapshot_ad_or_episode_without_album`
  - `test_volume_none_when_unsupported`
  - `test_days_left` (`days_left(0, 0) == 183`, `days_left(0, 183*86400) == 0`)
  - `test_configured_playlists_skip_ones_that_fail`
- [ ] **Step 2:** `venv/Scripts/python -m pytest tests/test_spotify.py -q` fails (no module).
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Same command passes.
- [ ] **Step 5:** Commit `feat: Spotify token and playback state`.

### Task 2: Controls and routes

**Files:** Create `app/routes/spotify.py`. Modify `app/services/spotify.py`, `app/main.py`, `app/routes/day.py` (`/api/config` adds `"spotify": bool`), `tests/test_spotify.py`.

**Interfaces (produces):**
- `class SpotifyError(Exception)` carrying the message for the screen.
- `async control(client, action: str, device_id: str | None = None, context_uri: str | None = None, percent: int | None = None) -> None`, actions `play|pause|next|previous|volume|transfer`.
- `GET /api/spotify` → `{"data","updated_at","error"}`; reuses an answer under 4 s old; on failure keeps the last data and sets `error` to `Couldn't reach Spotify`.
- `POST /api/spotify/{action}` with optional JSON `{device_id, context_uri, percent}`; drops the cached answer. Errors: 404 unknown action, 422 percent outside 0–100 or context_uri not starting `spotify:`, 409 signed out, 502 with `detail`:
  404 → `Open Spotify on your PC or phone`; 403 → `Spotify won't allow that here`; 429 → `Spotify is busy, try again`; other → `Couldn't reach Spotify`.

- [ ] **Step 1: Failing tests:** each action sends the right method, path, query and body; `test_vanished_device_message`; `test_control_drops_cached_state`; `test_get_keeps_last_data_on_failure`; `test_bad_percent_and_uri_rejected`; `test_config_reports_spotify`; `test_controls_need_header_and_signin`; `test_no_token_in_response_or_error`.
- [ ] **Step 2:** Run, fail.  - [ ] **Step 3:** Implement.  - [ ] **Step 4:** Run, pass.
- [ ] **Step 5:** Commit `feat: Spotify controls and API`.

### Task 3: One-time sign-in script

**Files:** Create `scripts/spotify_login.py`, `tests/test_spotify_login.py`. Modify `.env.example`, `README.md`.

**Interfaces (produces):** `pkce_pair() -> tuple[str, str]`, `authorize_url(client_id, challenge, state) -> str`, `async exchange(client, code, verifier) -> str` (refresh token). `main()` changes to the repo root, listens on 127.0.0.1:8888, checks `state`, saves the token.

- [ ] **Step 1: Failing tests:** challenge is unpadded base64url SHA-256 of the verifier; URL carries redirect, scopes, `S256`, state; `exchange` posts `grant_type=authorization_code` with the verifier and no secret.
- [ ] **Step 2:** Run, fail.  - [ ] **Step 3:** Implement; add the settings and setup steps to `.env.example` and README.  - [ ] **Step 4:** Run, pass.
- [ ] **Step 5:** Commit `feat: Spotify sign-in script`.

### Task 4: Night view panel

**Files:** Modify `web/index.html`, `web/style.css`, `web/logic.js`, `web/app.js`, `tests/logic.test.mjs`.

**Interfaces (produces):** in `logic.js`, `progressPercent(track, playing, sinceMs) -> number` (0–100), `pickDevice(devices, chosenId) -> string | null` (chosen if listed, else the active one, else the only one), `renewText(days) -> string` (`""` above 14, else `Spotify sign-in ends in N days`, `tomorrow`/`today` for 1/0).

- [ ] **Step 1: Failing tests** for the three functions.
- [ ] **Step 2:** `node --test tests/logic.test.mjs` fails.
- [ ] **Step 3:** Implement. `body.night.has-spotify`: areas `"now now scores" "spotify spotify scores" "lights lights lights"`, departures and game hidden. Panel: art, title, artist, progress bar, previous/play-pause/next, `−`/`+` volume (steps of 10, only when `volume` is a number), device buttons, up to four playlists. Poll only while on the night view and signed in; fetch at once on switching to it. Signed out: `Run scripts/spotify_login.py on the mini PC`. No devices: `Open Spotify on your PC or phone`. Several devices and none chosen: `Pick where to play`. A failed control shows `detail` for 8 s.
- [ ] **Step 4:** `node --test tests/logic.test.mjs` passes.
- [ ] **Step 5:** Browser check at 1024x768 against a stand-in Spotify: playing, nothing playing, signed out, failed control, day view unchanged, night view without Spotify unchanged, no clipping.
- [ ] **Step 6:** Commit `feat: Spotify panel on the night view`.
