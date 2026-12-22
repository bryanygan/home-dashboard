"""Today's events from Google Calendar's secret iCal address."""
from __future__ import annotations

import asyncio
from datetime import date, datetime, time, timedelta

import httpx
import recurring_ical_events

from app import clock
from app.config import settings
from app.services import ics


def _local(value: date) -> datetime:
    """A date is an all-day event; a time without a zone is already local."""
    if not isinstance(value, datetime):
        return datetime.combine(value, time(), clock.tz())
    return value.astimezone(clock.tz()) if value.tzinfo else value.replace(tzinfo=clock.tz())


def events(calendars: list, now: datetime) -> dict:
    try:
        return _events(calendars, now)
    except Exception:  # library errors can quote event text
        raise RuntimeError("Calendar events couldn't be read") from None


def _events(calendars: list, now: datetime) -> dict:
    today = now.astimezone(clock.tz()).date()
    start = datetime.combine(today, time(), clock.tz())
    midnight = datetime.combine(today + timedelta(days=1), time(), clock.tz())
    end = datetime.combine(today + timedelta(days=2), time(), clock.tz())

    found = []
    for calendar in calendars:
        for e in recurring_ical_events.of(calendar).between(start, end):
            if str(e.get("STATUS", "")).upper() == "CANCELLED":
                continue
            raw = e["DTSTART"].dt
            begins = _local(raw)
            ends = _local(e.end) if e.end else begins
            found.append({
                "title": str(e.get("SUMMARY", "(no title)")),
                "start": begins.timestamp(),
                "end": ends.timestamp(),
                "all_day": not isinstance(raw, datetime),
                "location": str(e.get("LOCATION", "")),
            })
    found.sort(key=lambda e: (not e["all_day"], e["start"]))
    return {
        "today": [
            e for e in found
            if e["start"] < midnight.timestamp() and (e["end"] > start.timestamp() or e["start"] >= start.timestamp())
        ],
        "tomorrow_first": next(
            (e for e in found if not e["all_day"] and e["start"] >= midnight.timestamp()), None
        ),
    }


async def fetch_events(client: httpx.AsyncClient) -> dict:
    calendars = await asyncio.gather(*(ics.fetch(client, url) for url in settings.CALENDAR_URLS))
    return await asyncio.to_thread(events, list(calendars), clock.now())
