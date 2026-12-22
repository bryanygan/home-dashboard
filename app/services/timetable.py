"""SEPTA's published timetable, cut down to the few legs the dashboard needs.

A leg is "route:from_stop:to_stop".
"""
from __future__ import annotations

import asyncio
import csv
import io
import json
import logging
import os
import time
import zipfile
from datetime import date, datetime, timedelta
from typing import NamedTuple

import httpx

from app.clock import tz
from app.config import settings

log = logging.getLogger(__name__)

GTFS_URL = "https://www3.septa.org/developer/gtfs_public.zip"
# Game night: 30th St to City Hall on the L, then the B to NRG Station
GAME_L = "L1:21532:1392"
GAME_B = "B1:33029:152"
_MAX_AGE = 24 * 3600
_DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


class Ride(NamedTuple):
    dep: datetime
    arr: datetime
    trip_id: str


def all_legs() -> list[str]:
    return list(dict.fromkeys([*settings.TRANSIT_LEGS, GAME_L, GAME_B]))


def _seconds(hms: str) -> int:
    h, m, s = hms.split(":")
    return int(h) * 3600 + int(m) * 60 + int(s)


def build(gtfs_public_zip: bytes, legs: list[str]) -> dict:
    outer = zipfile.ZipFile(io.BytesIO(gtfs_public_zip))
    feed = zipfile.ZipFile(io.BytesIO(outer.read("google_bus.zip")))

    def rows(name: str):
        return csv.DictReader(io.TextIOWrapper(feed.open(name), "utf-8-sig"))

    parsed = {leg: leg.split(":") for leg in legs}
    routes = {p[0] for p in parsed.values()}
    stops = {s for p in parsed.values() for s in p[1:]}
    trips = {r["trip_id"]: r for r in rows("trips.txt") if r["route_id"] in routes}

    visits: dict[str, dict[str, tuple[int, str, str]]] = {}
    for r in rows("stop_times.txt"):
        if r["stop_id"] in stops and r["trip_id"] in trips:
            visits.setdefault(r["trip_id"], {})[r["stop_id"]] = (
                int(r["stop_sequence"]), r["arrival_time"], r["departure_time"],
            )

    out: dict[str, list] = {leg: [] for leg in legs}
    for trip_id, seen in visits.items():
        trip = trips[trip_id]
        for leg, (route, start, end) in parsed.items():
            if trip["route_id"] == route and start in seen and end in seen and seen[start][0] < seen[end][0]:
                out[leg].append(
                    [trip["service_id"], trip_id, _seconds(seen[start][2]), _seconds(seen[end][1])]
                )

    calendar = {
        r["service_id"]: {
            "days": "".join(r[d] for d in _DAYS),
            "start": r["start_date"],
            "end": r["end_date"],
        }
        for r in rows("calendar.txt")
    }
    exceptions: dict[str, dict[str, int]] = {}
    for r in rows("calendar_dates.txt"):
        exceptions.setdefault(r["date"], {})[r["service_id"]] = int(r["exception_type"])

    return {"legs": out, "calendar": calendar, "exceptions": exceptions}


def _active(tt: dict, day: date) -> set[str]:
    stamp = day.strftime("%Y%m%d")
    active = {
        sid for sid, c in tt["calendar"].items()
        if c["start"] <= stamp <= c["end"] and c["days"][day.weekday()] == "1"
    }
    for sid, kind in tt["exceptions"].get(stamp, {}).items():
        if kind == 1:
            active.add(sid)
        else:
            active.discard(sid)
    return active


def rides_on(tt: dict, leg: str, service_date: date) -> list[Ride]:
    """All rides of one service day, soonest first."""
    active = _active(tt, service_date)
    # GTFS measures from "noon minus 12 hours", which stays right across DST changes.
    noon = datetime(service_date.year, service_date.month, service_date.day, 12, tzinfo=tz())
    base = noon.timestamp() - 12 * 3600
    rides = [
        Ride(
            datetime.fromtimestamp(base + dep, tz()),
            datetime.fromtimestamp(base + arr, tz()),
            trip_id,
        )
        for sid, trip_id, dep, arr in tt["legs"].get(leg, [])
        if sid in active
    ]
    return sorted(rides)


def upcoming(tt: dict, leg: str, after: datetime, limit: int = 3) -> list[Ride]:
    today = after.astimezone(tz()).date()
    rides = [
        r
        for offset in (-1, 0, 1)  # yesterday's late trips can still be running
        for r in rides_on(tt, leg, today + timedelta(days=offset))
        if r.dep >= after
    ]
    return sorted(rides)[:limit]


def _read(path: str) -> dict | None:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _write(path: str, content: bytes, legs: list[str]) -> dict:
    tt = build(content, legs)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(tt, f)
    os.replace(path + ".tmp", path)
    return tt


_memo: tuple[str, float, dict | None] = ("", 0.0, None)
_RETRY_AFTER = 15 * 60
_failed: tuple[str, float] = ("", 0.0)
_lock: tuple[asyncio.AbstractEventLoop, asyncio.Lock] | None = None


def _get_lock() -> asyncio.Lock:
    global _lock
    loop = asyncio.get_running_loop()
    if _lock is None or _lock[0] is not loop:
        _lock = (loop, asyncio.Lock())
    return _lock[1]


async def _on_disk(path: str, legs: list[str]) -> tuple[dict | None, float]:
    """The saved timetable if it covers these legs, and when it was written."""
    global _memo
    mtime = os.path.getmtime(path) if os.path.exists(path) else 0.0
    if _memo[0] != path or _memo[1] != mtime:
        _memo = (path, mtime, await asyncio.to_thread(_read, path))
    tt = _memo[2]
    return (tt if tt is not None and set(legs) <= set(tt["legs"]) else None), mtime


async def load(
    client: httpx.AsyncClient, legs: list[str] | None = None, refresh: bool = True
) -> dict:
    """Return the timetable, re-downloading daily. An old copy beats no copy.

    With refresh=False nothing is downloaded, so callers answering the screen never wait.
    """
    global _memo, _failed
    legs = legs or all_legs()
    path = os.path.join(settings.DATA_DIR, "timetable.json")
    if not refresh:
        old, _ = await _on_disk(path, legs)
        if old is None:
            raise LookupError("timetable not downloaded yet")
        return old
    async with _get_lock():
        old, mtime = await _on_disk(path, legs)
        now = time.time()
        if old is not None and (
            now - mtime < _MAX_AGE or (_failed[0] == path and now - _failed[1] < _RETRY_AFTER)
        ):
            return old
        try:
            resp = await client.get(GTFS_URL, timeout=120.0, follow_redirects=True)
            resp.raise_for_status()
            tt = await asyncio.to_thread(_write, path, resp.content, legs)
        except Exception as e:
            if old is None:
                raise
            _failed = (path, now)
            log.warning("Timetable update failed, keeping the old one: %s", e)
            return old
        _memo = (path, os.path.getmtime(path), tt)
        return tt
