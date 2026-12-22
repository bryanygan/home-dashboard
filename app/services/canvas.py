"""Assignments due soon, from the Canvas calendar feed."""
from __future__ import annotations

import re
from datetime import datetime, time, timedelta

import httpx

from app import clock
from app.config import settings
from app.services import ics

WINDOW = timedelta(days=7)


def assignments(calendar, now: datetime) -> list[dict]:
    out = []
    for e in calendar.walk("VEVENT"):
        uid = str(e.get("UID", ""))
        if "assignment" not in uid or "DTSTART" not in e:
            continue
        raw = e["DTSTART"].dt
        all_day = not isinstance(raw, datetime)
        if all_day:  # due "that day" lasts until the day ends
            due = datetime.combine(raw, time(23, 59), clock.tz())
        else:
            due = raw if raw.tzinfo else raw.replace(tzinfo=clock.tz())
        if not (now <= due and due.date() <= (now + WINDOW).date() and (all_day or due <= now + WINDOW)):
            continue
        summary = str(e.get("SUMMARY", "")).strip()
        match = re.fullmatch(r"(.*?)\s*\[([^\]]+)\]", summary)
        title, course = match.groups() if match else (summary, "")
        out.append({"id": uid, "title": title, "course": course, "due": due.timestamp(), "all_day": all_day})
    return sorted(out, key=lambda a: a["due"])


async def fetch_assignments(client: httpx.AsyncClient) -> list[dict]:
    feed = await ics.fetch(client, settings.CANVAS_FEED_URL)
    try:
        return assignments(feed, clock.now())
    except Exception:  # library errors can quote assignment text
        raise RuntimeError("Canvas feed couldn't be read") from None
