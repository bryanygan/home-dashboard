"""Fetch a private calendar feed. Errors never carry the link."""
from __future__ import annotations

import httpx
import icalendar


async def fetch(client: httpx.AsyncClient, url: str) -> icalendar.Calendar:
    url = url.replace("webcal://", "https://", 1)
    try:
        resp = await client.get(url, timeout=30.0, follow_redirects=True)
    except httpx.HTTPError as e:
        raise RuntimeError(f"Calendar feed unreachable ({type(e).__name__})") from None
    if resp.status_code != 200:
        raise RuntimeError(f"Calendar feed returned {resp.status_code}")
    if not resp.content.lstrip().startswith(b"BEGIN:VCALENDAR"):
        raise RuntimeError("Calendar feed link didn't return a calendar; it may have expired")
    return icalendar.Calendar.from_ical(resp.content)
