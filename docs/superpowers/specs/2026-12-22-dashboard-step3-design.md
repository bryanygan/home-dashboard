# Dashboard, step 3: Spotify

## Intent
Winding down at night, see what's playing, control it, and start music without picking up the phone. Music plays on the owner's main PC or phone (with a Bluetooth speaker), not the iPad.

## Goals
- Now playing: art, track, artist, progress; previous, play/pause, next.
- Choose where to play (from the devices Spotify reports) and start one of a few favorite playlists.
- Volume, only when the current device supports it.

## Non-goals
Search, queue editing, liking songs, playing audio on the iPad.

## Constraints
- Spotify Premium; a personal developer app (client ID, no secret in the repo).
- A device is only listed while Spotify is running on it. The screen cannot wake a phone or PC.
- Since July 2026 the sign-in [expires six months](https://developer.spotify.com/blog/2026-06-18-refresh-token-expiration) after it is made.

## Approaches
| Approach | Trade-off |
|---|---|
| **Spotify Web API from the hub (chosen)** | Controls the real devices. Needs a one-time sign-in, repeated every six months. |
| Spotify's embedded player on the iPad | No developer app, but plays only previews or on the iPad itself, and can't control other devices. |
| Control the PC's media keys | No Spotify setup, but needs an agent on the main PC and does nothing for the phone. |

## Design
- **Sign-in:** a script run once on the mini PC opens the browser (redirect `http://127.0.0.1:8888/callback`, PKCE). The token is kept in `data/`.
- **Renewal:** the screen warns two weeks before expiry, and says how to renew once expired.
- **Night view:** clock, Spotify, scores, lights, as in the original mockup. Departures and game cards leave the night view; tapping the clock shows the day view (builder's call).
- **Day view:** unchanged.
- **Nothing playing:** shows the playlists and device choice. With no device listed: "Open Spotify on your PC or phone".
- **Playlists:** your own first four, or those listed in `SPOTIFY_PLAYLISTS` (builder's call).
- **Refresh:** every 5 seconds while the night view is showing, otherwise not at all (builder's call: stays within Spotify's limits).
- **Errors:** a failed control says so and shows the true state. Not set up means no panel.

## Done when
Tests cover token refresh and expiry, state parsing, controls and failures. Checked at 1024x768. Tried against the real account on the mini PC.

## Needed from the owner
Create an app at developer.spotify.com with that redirect address, put `SPOTIFY_CLIENT_ID` in `.env`, run the sign-in script.
