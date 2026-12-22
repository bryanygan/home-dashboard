# Dashboard, step 2: your day

## Intent
Walking past the screen, see what's on today, what coursework is due and what you meant to do. Keep it private, since this is now personal data.

## Goals
- Today's Google Calendar events, and tomorrow's first one at night.
- Canvas assignments due in the next 7 days.
- Todoist tasks due today or overdue, checked off from the iPad.
- Sign-in between the iPad and the mini PC.

## Non-goals
Creating events or tasks on the screen. Grades or announcements. Suggestions and TikTok (step 4). Spotify (step 3). Remote access from outside home.

## Anti-goals
- Finished or stale items shown as current.
- Feed links, tokens or the passcode appearing in the repo (public), logs, `/healthz` or error text.

## Constraints
Same as step 1: iPad at 1024x768, Windows mini PC, plain HTML/CSS/JS, cache-first hub.

## Approaches: reminders
| Approach | Trade-off |
|---|---|
| **Todoist API (chosen)** | Two-way sync with a personal token. A new app on the phone. |
| Apple Reminders sent by an iPhone Shortcut | Keeps the habit, but one-way, scheduled, home Wi-Fi only. |
| Google Tasks | Beside Google Calendar, but needs a Google developer project and sign-in. |

## Approaches: sign-in (proposed)
| Approach | Trade-off |
|---|---|
| **Passcode typed once per device, then a long-lived cookie (proposed)** | Simple on the iPad. Traffic is still plain HTTP, so someone capturing your Wi-Fi traffic could steal it. |
| The existing key in the page address | Already built, but the key sits in the address and history. |
| HTTPS with a certificate | Protects the traffic, but means installing and renewing a certificate on the iPad. |

## Design
- **Calendar:** Google's secret iCal address, one or more, read every 5 minutes. Repeating, moved, cancelled and all-day events shown correctly.
- **Canvas:** the Canvas calendar feed, read every 15 minutes. The feed can't tell what's submitted, so tapping an assignment hides it on this dashboard (builder's call). An access token is a later improvement.
- **Reminders:** Todoist tasks, every minute. A tap completes the task in Todoist; a failure restores it and says so. Replaces the old `todos.json` file reader.
- **Sign-in:** `DASHBOARD_PASSCODE` in `.env`. Without a valid cookie, the page shows a passcode box and every `/api` request is refused. Repeated wrong tries are slowed. Changing the passcode signs every device out. `/healthz` stays open but says nothing personal. `SMARTPANEL_API_KEY` keeps working for scripts.
- **Screen:** day view gains Today with reminders, and Canvas, as in the original mockup. Scores move to the night view only. Night adds tomorrow's first event.
- **Not set up:** a source with no link or token has no panel.

## Done when
Tests cover event expansion and time zones, the 7-day window, hiding and completing, and sign-in. Checked at 1024x768 in both modes with each source down. Running on the mini PC.

## Needed from the owner
Entered in `.env` on the mini PC: Google secret iCal address, Canvas calendar feed link, Todoist API token, a passcode.
