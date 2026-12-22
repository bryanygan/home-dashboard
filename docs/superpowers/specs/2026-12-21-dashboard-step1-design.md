# Dashboard, step 1: the screen

## Intent
An always-on screen on an old iPad that answers "what do I need before I head out?" by day and stays quiet by night. The Phase 1 backend (`instructions.txt`) exists but has no screen.

## Goals
- Day: clock, weather, what to wear, lights left on, departures, Sixers game-night leave time.
- Night: clock, tomorrow's weather, Sixers and NFL scores, light controls.
- Readable while walking past. Runs for weeks without being touched.

## Non-goals (later steps)
Step 2: calendar, Canvas, reminders. Step 3: Spotify. Step 4: suggestions, TikTok.

## Anti-goals
- Showing old data as if it were current.
- Showing sample or placeholder data on the real screen.
- Putting the home address, passwords or tokens in this repository (it is public).

## Constraints
- iPad 6th generation (A1893), iPadOS 17 assumed (to be confirmed): Safari, 1024x768 landscape.
- Hub runs on a Windows mini PC that also runs Homebridge. Pi-hole v6.3 stays on the Raspberry Pi.

## Approaches
| Approach | Trade-off |
|---|---|
| **Existing FastAPI hub on the mini PC, serving a web page (chosen)** | Reuses the backend, has headroom, leaves the Pi's DNS alone. Needs Windows setup. |
| Hub on the Raspberry Pi 3 | What the code targets, but about 900 MB RAM, already using swap, and runs DNS. |
| Home Assistant | Ready-made panels, but starts over and still needs custom commute, outfit and TikTok work. |

Look: the original card mockups (`2026-12-21-mockups.html`, same folder). Three alternatives (departure board, street window, transit line) were shown and set aside; the owner will tweak the look later, so colours and layout values belong in one easily edited stylesheet.

## Design

### Page
- Plain HTML, CSS and JavaScript served by the hub. No build step (builder's call: easy to tweak).
- Polls the hub's cached endpoints. Each panel fails on its own and shows "as of <time>" when stale.
- Day from 06:00, night from 20:00. Tapping the clock flips the mode until the next switch.
- Panels for later steps are left out, not faked. Departures, game card and scores take the space.
- Opened from the Home Screen for full screen, with Auto-Lock set to Never.

### Data
- **Weather:** existing Open-Meteo job, plus hourly rain and tomorrow's forecast.
- **What to wear:** fixed rules on temperature, rain, snow and wind (builder's call: free, predictable).
- **Lights:** existing Homebridge endpoints, plus "all off". A tap updates the screen at once, then re-syncs; a failure reverts it and says so. Homebridge needs insecure mode for control.
- **Departures:** from 30th Street toward Center City. Trolleys and chosen bus routes use SEPTA live data. The L and B use the timetable plus service alerts, and are not labelled live. Verify against SEPTA's feeds before building.
- **Game night:** tap "I'm going" on an upcoming home game. The card shows leave-by and arrival: walk, L to 15th, B to NRG. Target arrival is 30 minutes before tip-off.
- **Scores:** Sixers with top performers, and the Eagles game. Source is a public scores feed (builder's call; ESPN's unofficial one is the candidate).
- **Pi-hole:** rewrite the client for the v6 API with an app password. Not shown on screen beyond a small warning if blocking is off or unreachable (builder's call).

### Settings
Coordinates, walk time (default 8 minutes), stops and routes, light IDs and credentials come from `.env` on the mini PC.

### Running on Windows
- Ping and file paths must work on Windows.
- Starts at boot and restarts on failure. Setup steps go in the README. The systemd unit stays for Linux.
- Firewall rule limited to the home network.

### Access
**Later (requested by the owner, not in step 1):** authentication between the iPad and the mini PC, so the dashboard is not open to everyone on the network. Step 1 should not make this harder: keep all data and actions under `/api`, so one check can cover them.

Until then, no key by default: anyone on the home network can view and switch lights. An optional key still works. Light-changing requests require a custom header so other websites can't trigger them (builder's call).

## Done when
- Automated tests cover outfit rules, departure and leave-by calculations, mode switching and the Pi-hole v6 client.
- The page is checked at 1024x768 in both modes, with each data source down.
- It runs on the mini PC and the iPad.

## Needed from the owner
Before going live: Homebridge login, Pi-hole app password, home coordinates, confirmation of iPadOS version. Entered on the mini PC, never committed.
