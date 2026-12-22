# Dashboard Step 2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox syntax.

**Goal:** Show today's events, Canvas due dates and Todoist tasks, behind a passcode.

**Architecture:** Same cache-first hub. One service per source, a signed-cookie check in the existing global dependency, and new panels in `web/`.

**Tech Stack:** Python 3.14, FastAPI, httpx, `icalendar`, `recurring-ical-events`, pytest; plain JS with `node --test`.

**Spec:** [step 2 design](../specs/2026-12-22-dashboard-step2-design.md)

## Global Constraints
- Public repo: no feed links, tokens, passcode or address committed.
- Feed links, tokens and the passcode never reach logs, `/healthz` or error text.
- Explicit `zoneinfo`; writes need `X-SmartPanel: 1`; cache GETs return `{data, updated_at, error}`.
- A source with no link or token starts no job and has no panel. Never show placeholder data.

## Review Focus
1. Signed out or cookie rejected: page shows the passcode box and drops personal data (Task 2, 6).
2. All-day, repeating, moved and cancelled events, late-evening UTC times (Task 3).
3. Accidental "Done" on an assignment can be undone (Task 4, 6).
4. A poll must not bring back a task just completed; a failed completion restores it (Task 5, 6).
5. A broken or HTML feed (expired link) is an error, not an empty day (Task 3, 4).

### Task 1: Safe errors, settings, small store
Create `app/safe.py` (`redact(text: str) -> str`: URLs become `<url>`), `app/store.py` (`read_ids(name) -> set[str]`, `set_id(name, id, present: bool)`, files in `DATA_DIR/<name>.json`). `_refresh_loop` redacts both log and cached error. `gameplan.going_ids/set_going` use the store. Settings: `CALENDAR_URLS: list[str]`, `CANVAS_FEED_URL`, `TODOIST_TOKEN`, `DASHBOARD_PASSCODE`; drop `TODOS_FILE_PATH`, `REFRESH_TODOS` default 60; add `REFRESH_CALENDAR=300`, `REFRESH_CANVAS=900`.
- [ ] Tests: `test_errors_lose_urls`, `test_store_round_trip`. Red, implement, green, commit.

### Task 2: Sign-in
Create `app/session.py` (`token() -> str`: HMAC of a random `DATA_DIR/session.key` with the passcode; `valid(cookie) -> bool`), `app/routes/session.py`. `GET /api/session -> {"required","signed_in"}` (renews the cookie when valid); `POST /api/session {"passcode"}` sets cookie `smartpanel` (HttpOnly, SameSite=Strict, 400 days). Five wrong tries from an address lock it for 60 s (429). `verify_api_key` allows: nothing configured, a right `X-API-KEY`, or a valid cookie; `/healthz` and `/api/session` are exempt.
- [ ] Tests: `test_open_when_nothing_set`, `test_passcode_required`, `test_right_passcode_signs_in`, `test_changed_passcode_signs_out`, `test_lockout_after_five`, `test_api_key_still_works`, `test_post_session_needs_header`. Red, implement, green, commit.

### Task 3: Google Calendar
Create `app/services/ics.py` (`async fetch(client, url) -> icalendar.Calendar`, raising `RuntimeError` without the URL on HTTP or parse failure) and `app/services/gcal.py`:
`events(calendars: list, now: datetime) -> {"today": [Event], "tomorrow_first": Event|None}`, `Event = {"title","start": epoch,"end": epoch,"all_day": bool,"location"}`; `fetch_events(client)`. Skip `STATUS:CANCELLED`. `tomorrow_first` is the first timed event tomorrow. Route `GET /api/calendar`.
- [ ] Tests: weekly repeat, moved instance, cancelled instance, all-day, UTC evening lands on the local day, `test_html_instead_of_calendar_raises_without_url`. Red, implement, green, commit.

### Task 4: Canvas
Create `app/services/canvas.py`: `assignments(cal, now) -> [{"id","title","course","due": epoch,"all_day"}]`, `fetch_assignments(client)`. Only UIDs containing `assignment`; `Title [COURSE]` split; due from now to now + 7 days; a date-only due lasts to the end of that day. Routes `GET /api/canvas` (hidden ids removed), `POST` and `DELETE /api/canvas/{id}/hide` (store `canvas_hidden`).
- [ ] Tests: window edges, events excluded, course split, hide then undo. Red, implement, green, commit.

### Task 5: Todoist
Replace `app/services/todos.py`: `fetch_todos(client) -> {"items": [{"id","content","due": epoch|None,"has_time": bool,"overdue": bool,"priority": int}]}`, `complete(client, task_id)`. `GET https://api.todoist.com/api/v1/tasks/filter?query=today | overdue`, follow `next_cursor`; `POST …/api/v1/tasks/{id}/close` (204); `Authorization: Bearer`. `due.date` may be a date, a local datetime, or UTC with `Z`. Sort: overdue, then due, then priority (4 is most urgent). Completed ids are filtered from later fetches for 2 minutes. Route `POST /api/todos/{id}/complete` (502 on failure, cache unchanged). Start jobs for Tasks 3 to 5 only when configured; `GET /api/config -> {"panels": [...]}` from `calendar`, `canvas`, `todos`.
- [ ] Tests: three due forms, pagination, completion removes from cache, stale fetch stays filtered, failure keeps it, `test_config_lists_only_configured`. Red, implement, green, commit.

### Task 6: The screen
Modify `web/`. `logic.js`: `upcoming(events, nowMs)` (drop ended), `dueText(epoch, hasTime, now) -> str` ("Today", "Today 5:00", "Tomorrow", "Fri", "Overdue"). Passcode box on any 401, which clears all data. Day columns: departures and game; Today (events, reminders with tap circle); Canvas with "Done" and a 10 s "Undo". Scores only at night. Night adds "Tomorrow: 10:00 Class". Panels follow `/api/config`; with none, step 1's day layout.
- [ ] Tests in `logic.test.mjs` for both functions. Red, implement, green. Check in a browser at 1024x768: signed out, both modes, sources failing, none configured. Commit.

### Task 7: Docs
`.env.example`, `README.md` (where to copy each link and token, passcode), remove sharing-warning text that sign-in replaces.
- [ ] Full test run, commit.
