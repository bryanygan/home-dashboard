"""Departures from 30th Street: timetable, plus live delays for trolleys and buses."""
from __future__ import annotations

import asyncio
import html
import logging
import re
from datetime import datetime, timedelta

import httpx

from app import clock
from app.config import settings
from app.services import timetable

log = logging.getLogger(__name__)

TRIPS_URL = "https://www3.septa.org/api/v2/trips/"
ALERTS_URL = "https://www3.septa.org/api/v2/alerts/"
_NO_GPS_ROUTES = {"L1", "B1"}  # SEPTA has no live positions for these
_NO_DELAY = 998
HORIZON = timedelta(hours=6)  # tomorrow's trains are noise
_PLACES = {"1392": "15th St", "6060": "15th St", "283": "13th St", "6059": "13th St", "2455": "13th St"}


def _name(route: str) -> str:
    return {"L1": "L", "B1": "B"}.get(route, route)


async def _delays(client: httpx.AsyncClient, route: str) -> dict[str, float]:
    """{trip_id: minutes late}. Empty when the live feed is unavailable."""
    try:
        resp = await client.get(TRIPS_URL, params={"route_id": route}, timeout=8.0)
        resp.raise_for_status()
        return {
            str(t["trip_id"]): t["delay"]
            for t in resp.json()
            if isinstance(t.get("delay"), (int, float)) and t["delay"] != _NO_DELAY
        }
    except Exception as e:
        log.warning("Live data for %s unavailable: %s", route, e)
        return {}


_SEVERITY = {"SEVERE": 0, "WARNING": 1}
_SOON = timedelta(hours=12)


def _when(raw: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(raw).replace(tzinfo=clock.tz())
    except (TypeError, ValueError):
        return None


async def _alerts(client: httpx.AsyncClient, routes: set[str]) -> list[dict]:
    """Current and upcoming alerts, most severe first."""
    try:
        resp = await client.get(ALERTS_URL, timeout=8.0)
        resp.raise_for_status()
        now = clock.now()
        found = []
        for alert in resp.json():
            hit = routes & set(alert.get("routes") or [])
            text = html.unescape(re.sub(r"<[^>]+>", "", alert.get("subject") or "")).strip()
            start, end = _when(alert.get("start")), _when(alert.get("end"))
            if not hit or not text or (end and end < now) or (start and start > now + _SOON):
                continue
            if alert.get("effect") == "DETOUR":
                text = f"Detour: {text}"
            if start and start > now:
                text = f"From {start.strftime('%I %p').lstrip('0')}: {text}"
            rank = _SEVERITY.get(alert.get("severity"), 2)
            found.append((rank, {"route": _name(sorted(hit)[0]), "text": text}))
        return [a for _, a in sorted(found, key=lambda f: f[0])][:3]
    except Exception as e:
        log.warning("Service alerts unavailable: %s", e)
        return []


async def fetch_departures(client: httpx.AsyncClient) -> dict:
    tt = await timetable.load(client)
    now = clock.now()
    reachable = now + timedelta(minutes=settings.WALK_MINUTES)
    legs = [leg.split(":") + [leg] for leg in settings.TRANSIT_LEGS]
    routes = {route for route, *_ in legs}

    live_routes = sorted(routes - _NO_GPS_ROUTES)
    *delay_maps, alerts = await asyncio.gather(
        *(_delays(client, r) for r in live_routes), _alerts(client, routes | {"B1"})
    )
    delays = dict(zip(live_routes, delay_maps))

    departures = []
    for route, _start, end, leg in legs:
        # Start early so a late vehicle that is still catchable isn't missed
        for ride in timetable.upcoming(tt, leg, reachable - timedelta(minutes=20), 40):
            late = delays.get(route, {}).get(ride.trip_id)
            when = ride.dep + timedelta(minutes=late or 0)
            if reachable <= when <= now + HORIZON:
                departures.append({
                    "route": _name(route),
                    "to": _PLACES.get(end, "Center City"),
                    "time": when.timestamp(),
                    "live": late is not None,
                })
    departures.sort(key=lambda d: d["time"])
    # Two per kind, so five trolley lines can't hide the L or the buses
    counts: dict[str, int] = {}
    picked = []
    for d in departures:
        kind = d["route"][0] if d["route"][0] in "LT" else "bus"
        if counts.get(kind, 0) < 2 and len(picked) < 4:
            counts[kind] = counts.get(kind, 0) + 1
            picked.append(d)
    return {"departures": picked, "alerts": alerts}
