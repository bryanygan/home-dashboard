import os
import sys

# Tests must not depend on whatever is in a developer's .env
os.environ["SMARTPANEL_TZ"] = "America/New_York"
os.environ["SMARTPANEL_API_KEY"] = ""

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for name in ("DASHBOARD_PASSCODE", "CALENDAR_URLS", "CANVAS_FEED_URL", "TODOIST_TOKEN",
             "SPOTIFY_CLIENT_ID", "SPOTIFY_PLAYLISTS",
             "GITHUB_USER", "EVENT_TRACKER_URL"):
    os.environ[name] = ""
