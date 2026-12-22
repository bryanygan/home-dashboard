"""Fetch a private calendar feed. Errors never carry the link."""
from __future__ import annotations

import httpx
import icalendar


async def fetch(client: httpx.AsyncClient, url: str) -> icalendar.Calendar:
    url = url.replace("webcal://", "https://", 1)
    # Messages are fixed text: library errors can quote the link or the feed's contents,
    # and errors are visible signed out on /healthz.
    try:
        resp = await client.get(url, timeout=30.0, follow_redirects=True)
    except Exception as e:
        raise RuntimeError(f"Calendar feed unreachable ({type(e).__name__})") from None
    if resp.status_code != 200:
        raise RuntimeError(f"Calendar feed returned {resp.status_code}")
    if not resp.content.lstrip().startswith(b"BEGIN:VCALENDAR"):
        raise RuntimeError("Calendar feed link didn't return a calendar; it may have expired")
    try:
        return icalendar.Calendar.from_ical(resp.content)
    except Exception:
        raise RuntimeError("Calendar feed couldn't be read") from None
