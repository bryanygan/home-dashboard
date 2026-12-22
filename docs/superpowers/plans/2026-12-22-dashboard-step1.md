# Dashboard Step 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Put a day/night dashboard on the iPad, served by the existing hub running on the Windows mini PC.

**Architecture:** Keep the cache-first FastAPI hub: background jobs fill `cache`, GET endpoints only read it. Add transit, scores and outfit logic as services, and serve a build-free static page from `web/`.

**Tech Stack:** Python 3.14, FastAPI, httpx, pytest; plain HTML/CSS/JS, `node --test` (Node 24).

**Spec:** [docs/superpowers/specs/2026-12-21-dashboard-step1-design.md](../specs/2026-12-21-dashboard-step1-design.md). Look: `2026-12-21-mockups.html` beside it.

## Global Constraints

- iPad 6th gen (A1893), iPadOS 17 assumed: Safari, 1024x768 landscape.
- Hub runs on a Windows mini PC; Linux (`smartpanel.service`) must keep working.
- The repo is public: no address, coordinates, LAN IPs, passwords or tokens in committed files.
- Never show old data as current, and never show sample or placeholder data.
- Day from 06:00, night from 20:00. Default walk to 30th Street: 8 minutes. Arrive 30 minutes before tip-off. Home games only.
- L and B are timetable plus alerts, never labelled live.
- All data and actions stay under `/api` (authentication is added later).
- Non-GET `/api` requests require header `X-SmartPanel: 1`.
- Every cache-backed GET returns `{"data":…, "updated_at": epoch|null, "error": str|null}`.
- Time zone handling is always explicit `zoneinfo.ZoneInfo(settings.TZ)`; no naive `datetime.now()`.

## Review Focus

1. Wi-Fi or hub drops: page keeps last values, marks them "as of <time>", clock keeps running, recovers alone (Task 9).
2. Trains after midnight, weekends and holidays: correct service day (Task 5).
3. No departure or game available (empty feed, offseason, bye): panel says so, no crash (Tasks 6, 8, 9).
4. Game day opened after the leave-by time: says "Leave now" with the next trains (Task 7).
5. Homebridge down during a tap: light returns to its old state and the screen says it failed (Tasks 3, 9).

## File Structure

| File | Responsibility |
|---|---|
| `app/clock.py` | `now()` and `tz()` |
| `app/services/pihole.py` | Pi-hole v6 client |
| `app/services/outfit.py` | What-to-wear rules |
| `app/services/timetable.py` | SEPTA GTFS download, extract, query |
| `app/services/transit.py` | Departures with live delays and alerts |
| `app/services/gameplan.py` | Leave-by plan and "going" storage |
| `app/services/scores.py` | ESPN scores |
| `app/routes/dashboard.py` | departures, scores, games endpoints |
| `web/{index.html,style.css,logic.js,app.js}` | The screen |
| `scripts/{run.ps1,install-windows.ps1}` | Windows service setup |
| `tests/` | pytest and `logic.test.mjs` |

---

### Task 1: Test setup, settings and Windows support

**Files:** Create `requirements-dev.txt`, `app/clock.py`, `tests/conftest.py`, `tests/test_platform.py`. Modify `requirements.txt`, `app/config.py`, `app/services/network.py`, `.env.example`, `.gitignore`.

**Interfaces — Produces:**
- `clock.tz() -> ZoneInfo`, `clock.now() -> datetime` (aware).
- `settings.TZ` reads `SMARTPANEL_TZ`, then `TZ`, default `America/New_York`. (On Windows a `TZ` of this form corrupts C-runtime local time, so `.env.example` uses `SMARTPANEL_TZ`.)
- `settings.WALK_MINUTES: int = 8`, `settings.DATA_DIR: str = "data"`, `settings.PIHOLE_APP_PASSWORD: str` (fallback `PIHOLE_API_TOKEN`), `settings.TRANSIT_LEGS: list[str]`, default:
  `L1:21532:1392,T1:20643:283,T2:20643:283,T3:20643:283,T4:20643:283,T5:20643:283,21:20976:6059,42:20976:6059` (format `route:from_stop:to_stop`).
- `network.ping_command(host: str, timeout: int, platform: str) -> list[str]`, `network.parse_ping(returncode: int, output: str, platform: str) -> dict`.

- [ ] **Step 1:** `py -m venv venv`; add `tzdata` to `requirements.txt` (Windows has no zone database), `pytest` to `requirements-dev.txt`; `venv\Scripts\pip install -r requirements.txt -r requirements-dev.txt`. Loosen a pin only if it has no Python 3.14 wheel. Add `data/`, `logs/` to `.gitignore`.
- [ ] **Step 2:** Write tests:

```python
def test_windows_ping_command():
    assert ping_command("1.1.1.1", 2, "win32") == ["ping", "-n", "1", "-w", "2000", "1.1.1.1"]
def test_linux_ping_command():
    assert ping_command("1.1.1.1", 2, "linux") == ["ping", "-c", "1", "-W", "2", "1.1.1.1"]
def test_windows_unreachable_reply_is_down():   # Windows exits 0 here
    assert parse_ping(0, "Reply from 10.0.0.1: Destination host unreachable.", "win32")["up"] is False
def test_windows_latency():
    assert parse_ping(0, "Reply from 1.1.1.1: bytes=32 time<1ms TTL=57", "win32") == {"up": True, "latency_ms": 1.0}
def test_clock_uses_configured_zone():
    assert clock.now().tzinfo.key == "America/New_York"
```

- [ ] **Step 3:** Run `venv\Scripts\python -m pytest -q` — expect FAIL (names missing). Implement. Run again — PASS.
- [ ] **Step 4:** Commit `feat: settings, clock and Windows-safe network checks`.

### Task 2: Pi-hole v6 client

**Files:** Rewrite `app/services/pihole.py`; test `tests/test_pihole.py` (use `httpx.MockTransport`, drive with `asyncio.run`).

**Interfaces — Produces:** `fetch_status(client) -> {"status","queries_today","blocked_today","percent_blocked","gravity_last_updated"}` (unchanged shape).

API: `POST /api/auth {"password":…}` returns `session.sid`; send it as header `X-FTL-SID`; `GET /api/stats/summary` (`queries.total/blocked/percent_blocked`, `gravity.last_update`); `GET /api/dns/blocking` (`blocking`: `"enabled"`/`"disabled"`).

- [ ] **Step 1:** Tests: `test_maps_v6_fields` (total 12330, blocked 105, blocking enabled → `status == "enabled"`, `queries_today == 12330`); `test_reuses_session` (two fetches → exactly one auth POST; v6 limits sessions); `test_reauths_on_401`; `test_wrong_password_raises` (error text does not contain the password).
- [ ] **Step 2:** Run — FAIL. Implement with a module-level sid. Run — PASS.
- [ ] **Step 3:** Commit `feat: Pi-hole v6 API`.

### Task 3: Light control

**Files:** Modify `app/services/homebridge.py`, `app/routes/lights.py`, `app/auth.py`, `app/main.py`; test `tests/test_lights.py`.

**Interfaces — Produces:**
- `homebridge.apply_state(ids: list[str], on: bool) -> None` — updates the `lights` cache entry in place.
- `POST /api/lights/{id}/toggle` → `{"uniqueId","name","on"}`; `POST /api/lights/all_off` → `{"success_ids","failed_ids","errors","timestamp"}`.
- `all_off` targets cached lights that are on: all of them if a light filter is configured, otherwise only type `Lightbulb` (never unlisted outlets or switches).
- Homebridge gets its own `httpx.AsyncClient` (`app.state.homebridge`); `HOMEBRIDGE_VERIFY_TLS` applies only to it.

- [ ] **Step 1:** Tests (FastAPI `TestClient` without lifespan, mock Homebridge): `test_toggle_updates_cache`; `test_all_off_skips_unfiltered_outlets`; `test_homebridge_down_returns_502_and_cache_unchanged`; `test_post_without_header_is_403`; `test_get_needs_no_header`.
- [ ] **Step 2:** Run — FAIL. Implement; the header check lives in `verify_api_key`. Run — PASS.
- [ ] **Step 3:** Commit `feat: instant light state, all off, request header guard`.

### Task 4: Weather and what to wear

**Files:** Modify `app/services/weather.py`; create `app/services/outfit.py`; tests `tests/test_outfit.py`, `tests/test_weather.py`.

**Interfaces — Produces:**
- `weather.fetch_today` adds `feels_like_f`, `wind_mph`, `code`, `hourly` (next 12 h: `{"time","precip_probability","code"}`), `tomorrow` (`{"high_f","low_f","precip_probability"}`), `wear: list[str]`, `note: str|None`.
- `outfit.advise(feels_like_f: float|None, wind_mph: float|None, hourly: list[dict]) -> tuple[list[str], str|None]`

Rules, on feels-like °F: `<25` heavy coat, hat, gloves; `<40` warm coat, hoodie; `<55` jacket; `<68` light layer; `<80` t-shirt; else shorts, t-shirt. Any hour with precip ≥ 50: add umbrella and waterproof shoes; note `Rain after 3 PM` (first such hour). Snow codes {71,73,75,77,85,86}: waterproof boots instead, note `Snow after …`. Otherwise wind ≥ 20 and feels < 55: note `Windy, zip up`. No temperature: `([], None)`.

- [ ] **Step 1:** Tests: one per temperature band edge (24, 25, 40, 55, 68, 80); `test_rain_adds_umbrella_and_note`; `test_snow_uses_boots`; `test_missing_temperature`; `test_fetch_today_parses_tomorrow_and_hourly` (mock Open-Meteo, `forecast_days=2`, `wind_speed_unit=mph`).
- [ ] **Step 2:** Run — FAIL. Implement. Run — PASS.
- [ ] **Step 3:** Commit `feat: outfit advice and richer forecast`.

### Task 5: SEPTA timetable

**Files:** Create `app/services/timetable.py`; test `tests/test_timetable.py` (tiny in-memory GTFS zip).

**Interfaces — Produces:**
- `build(gtfs_public_zip: bytes, legs: list[str]) -> dict` — source `https://www3.septa.org/developer/gtfs_public.zip`, which nests `google_bus.zip` (includes L1, B1, T, buses). Keeps only the requested legs, `calendar.txt`, `calendar_dates.txt`.
- `upcoming(tt: dict, leg: str, after: datetime, limit: int = 3) -> list[Ride]`, `Ride(dep: datetime, arr: datetime, trip_id: str)`.
- `rides_on(tt: dict, leg: str, service_date: date) -> list[Ride]`
- `async load(client) -> dict` — cached at `DATA_DIR/timetable.json`; re-downloads when older than 24 h or legs changed; keeps the old file if the download fails. Parsing runs in `asyncio.to_thread`.

GTFS times may exceed 24:00 and belong to the previous service day; measure from "noon minus 12 h". `upcoming` must look at yesterday's, today's and tomorrow's service.

- [ ] **Step 1:** Tests: `test_weekday_vs_saturday_service`; `test_calendar_dates_add_and_remove` (holiday); `test_time_past_midnight` (`25:10:00` on Monday is found at Tuesday 00:50 as 01:10); `test_direction_requires_from_before_to`; `test_failed_download_keeps_old`.
- [ ] **Step 2:** Run — FAIL. Implement. Run — PASS.
- [ ] **Step 3:** Commit `feat: SEPTA timetable`.

### Task 6: Departures

**Files:** Create `app/services/transit.py`, `app/routes/dashboard.py`; modify `app/main.py`; test `tests/test_transit.py`.

**Interfaces:**
- Consumes: `timetable.load`, `timetable.upcoming`, `settings.TRANSIT_LEGS`, `settings.WALK_MINUTES`.
- Produces: `fetch_departures(client) -> {"departures":[{"route","to","time": epoch,"live": bool}], "alerts":[{"route","text"}]}`; cache key `departures`, every 30 s, timeout 300 s (first GTFS download); `GET /api/departures`.

Only departures at least `WALK_MINUTES` away; at most 4, soonest first. `route` shows `L`, `T1`…, `21`. `to` is `15th St` or `13th St` (from the `to` stop). Live delay: `GET https://www3.septa.org/api/v2/trips/?route_id=T1` → match `trip_id`, `delay` in minutes; `998` means none. Never apply to L1 or B1. Alerts: `GET https://www3.septa.org/api/v2/alerts/`, keep those whose `routes` include a shown route or `B1`, HTML stripped, using `subject`.

- [ ] **Step 1:** Tests: `test_live_delay_shifts_trolley`; `test_l_is_never_live`; `test_998_ignored`; `test_live_feed_down_falls_back_to_timetable`; `test_skips_departures_you_cannot_reach`; `test_no_departures_is_empty_list`.
- [ ] **Step 2:** Run — FAIL. Implement. Add a `retry` argument to `_refresh_loop` so a failed job retries after 60 s. Run — PASS.
- [ ] **Step 3:** Run the hub once and check `/api/departures` against SEPTA's site.
- [ ] **Step 4:** Commit `feat: departures from 30th Street`.

### Task 7: Game night

**Files:** Create `app/services/gameplan.py`; modify `app/routes/dashboard.py`; test `tests/test_gameplan.py`.

**Interfaces:**
- Consumes: `timetable.rides_on`, `timetable.upcoming`, `cache.get("scores")["data"]["next_home"]` (Task 8 shape: `{"id","start": epoch,"opponent"}`).
- Produces:
  - `plan(tt, tip: datetime, now: datetime, walk_min: int) -> {"leave_by","l_departs","b_departs","arrive": epoch, "leave_now": bool} | None`
  - `set_going(game_id: str, going: bool)`, `going_ids() -> set[str]` (stored in `DATA_DIR/going.json`)
  - `GET /api/games` → `[{"id","start","opponent","going","today","plan"}]`; `POST` and `DELETE /api/games/{id}/going`

Legs: `L1:21532:1392`, then 5 minutes to transfer, `B1:33029:152` (add both to the legs passed to `timetable.build`). Take the latest B arriving by tip − 30 min, then the latest L that makes it; `leave_by` = L departure − walk. If `leave_by < now`, set `leave_now` and use the next catchable trains.

- [ ] **Step 1:** Tests: `test_latest_trains_that_arrive_30_early`; `test_leave_now_when_late`; `test_no_service_returns_none`; `test_going_survives_reload`; `test_today_is_local_date` (7 PM Eastern tip is 00:00 UTC next day).
- [ ] **Step 2:** Run — FAIL. Implement. Run — PASS.
- [ ] **Step 3:** Commit `feat: game night leave-by`.

### Task 8: Scores

**Files:** Create `app/services/scores.py`; modify `app/routes/dashboard.py`, `app/main.py`; test `tests/test_scores.py` with trimmed real payloads in `tests/fixtures/`.

**Interfaces — Produces:** cache key `scores`, every 30 s; `GET /api/scores`:
`{"sixers": Game|null, "eagles": Game|null, "next_home": [≤3]}`,
`Game = {"id","state":"pre"|"in"|"post","detail","start","home":{"abbr","name","score"},"away":{…},"leaders":[{"name","text"}]}`.

Base `https://site.api.espn.com/apis/site/v2/sports/`: `basketball/nba/scoreboard`, `basketball/nba/teams/phi/schedule` (refetch hourly, ~1 MB), `football/nfl/scoreboard`. In the schedule `score` is an object (`displayValue`); in scoreboards a string. `sixers` is today's scoreboard game, else the last finished one from the schedule. Leaders: Sixers' `points`, `rebounds`, `assists` only.

- [ ] **Step 1:** Tests: `test_parses_scoreboard_game_and_leaders`; `test_falls_back_to_schedule`; `test_next_home_excludes_away_and_finished`; `test_eagles_bye_is_null`; `test_empty_offseason`.
- [ ] **Step 2:** Run — FAIL. Implement. Run — PASS.
- [ ] **Step 3:** Commit `feat: Sixers and Eagles scores`.

### Task 9: The screen

**Files:** Create `web/index.html`, `web/style.css`, `web/logic.js`, `web/app.js`, `tests/logic.test.mjs`; modify `app/main.py` (mount `web/` at `/` after the routers).

**Interfaces — Produces (`logic.js`, ES module):**
- `mode(now: Date, override: {mode, until}|null) -> "day"|"night"`
- `nextSwitch(now: Date) -> Date`
- `isStale(entry, maxAgeS, nowMs, fetchFailed) -> bool`
- `countdown(epochS, nowMs) -> string` (`"now"`, `"4 min"`, or a clock time beyond 60 min)

Layout follows the mockups with later-step panels removed. Day: clock + weather + wear across the top, lights left on (top right); below, departures (wide) with alerts, game card, scores. Night: clock + tomorrow, Sixers/Eagles column, next home game, light buttons. Colours, sizes and grid areas are CSS variables and `grid-template-areas` at the top of `style.css`.

Behaviour: poll lights 5 s, departures and scores 15 s, weather 60 s. Stale after: lights 60 s, departures 90 s, scores 120 s, weather 3 h; show `as of 8:12`, and hide countdowns that have passed. A light tap changes at once, reverts with `Couldn't reach Homebridge` on failure. All POSTs send `X-SmartPanel: 1`. `#key=…` in the URL is kept in `localStorage` and sent as `X-API-KEY`. Pi-hole warning only when disabled or erroring. Reload daily at 04:00 only if `/healthz` answers. Include `apple-mobile-web-app-capable` and `viewport` meta. Feed text is inserted with `textContent`.

- [ ] **Step 1:** Write `logic.test.mjs`: 05:59 night, 06:00 day, 19:59 day, 20:00 night; override holds until `until` then expires; `isStale` true on `error`, on fetch failure, on old `updated_at`, and on `null` data; `countdown` for −5 s, 250 s, 2 h.
- [ ] **Step 2:** Run `node --test tests/` — FAIL. Implement `logic.js` — PASS.
- [ ] **Step 3:** Build the page. Empty states: `No departures listed`, `No game today`.
- [ ] **Step 4:** Check in a browser at 1024x768, both modes: normal, each endpoint failing, hub stopped then restarted. No overflow or clipping.
- [ ] **Step 5:** Commit `feat: day and night dashboard page`.

### Task 10: Windows setup and docs

**Files:** Create `scripts/run.ps1`, `scripts/install-windows.ps1`; modify `README.md`, `.env.example`.

**Interfaces:** `run.ps1` starts uvicorn from the repo's `venv` on port 8100, appending to `logs\smartpanel.log`. `install-windows.ps1` (run as administrator) registers task `SmartPanel` at startup, restart on failure, no time limit, and a firewall rule for TCP 8100 on the Private profile only. Running it twice is safe.

- [ ] **Step 1:** Write both scripts. Check syntax: `[scriptblock]::Create((Get-Content -Raw scripts/install-windows.ps1))` parses without error.
- [ ] **Step 2:** README: Windows install, Homebridge insecure mode, Pi-hole app password (Settings → switch to Expert → Web interface / API), iPad Add to Home Screen and Auto-Lock Never, new env vars, curl examples with `-H "X-SmartPanel: 1"`, note that anyone on the home network can use it until authentication is added.
- [ ] **Step 3:** Full run of `python -m pytest -q` and `node --test tests/` — all PASS. No address, coordinates or LAN IPs appear in the diff.
- [ ] **Step 4:** Commit `docs: Windows mini PC setup`.

On the mini PC and iPad (needs the owner): install, fill `.env`, confirm lights, Pi-hole, and the page on the iPad.
