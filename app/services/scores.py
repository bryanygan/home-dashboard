"""Sixers and Eagles scores from ESPN's public (unofficial) feed."""
from __future__ import annotations

import time
from datetime import datetime

import httpx

BASE = "https://site.api.espn.com/apis/site/v2/sports"
_SCHEDULE_AGE = 3600  # the schedule is about 1 MB, so fetch it hourly
_schedule: tuple[float, list | None] = (0.0, None)


async def _events(client: httpx.AsyncClient, path: str) -> list:
    resp = await client.get(f"{BASE}/{path}", timeout=15.0)
    resp.raise_for_status()
    return resp.json().get("events") or []


async def _sixers_schedule(client: httpx.AsyncClient) -> list:
    global _schedule
    fetched, events = _schedule
    if events is None or time.time() - fetched > _SCHEDULE_AGE:
        events = await _events(client, "basketball/nba/teams/phi/schedule")
        _schedule = (time.time(), events)
    return events


def _start(event: dict) -> float:
    return datetime.fromisoformat(event["date"].replace("Z", "+00:00")).timestamp()


def _score(raw) -> str | None:
    """Scoreboards give a string, the schedule an object."""
    if isinstance(raw, dict):
        return raw.get("displayValue")
    return raw


def _side(event: dict, side: str) -> dict:
    return next(c for c in event["competitions"][0]["competitors"] if c["homeAway"] == side)


def _game(event: dict, team: str) -> dict:
    status = event["competitions"][0]["status"]["type"]
    out = {
        "id": str(event["id"]),
        "state": status.get("state", "pre"),
        "detail": status.get("shortDetail", ""),
        "start": _start(event),
        "leaders": [],
    }
    for side in ("home", "away"):
        c = _side(event, side)
        out[side] = {
            "abbr": c["team"]["abbreviation"],
            "name": c["team"].get("shortDisplayName", c["team"]["abbreviation"]),
            "score": _score(c.get("score")),
        }
        if c["team"]["abbreviation"] == team:
            for stat in c.get("leaders", []):
                top = (stat.get("leaders") or [None])[0]
                if top and stat.get("name") in ("points", "rebounds", "assists"):
                    out["leaders"].append({
                        "name": top["athlete"].get("shortName", ""),
                        "text": f"{top['displayValue']} {stat.get('shortDisplayName', '')}".strip(),
                    })
    return out


def _find(events: list, team: str) -> dict | None:
    for e in events:
        if any(c["team"]["abbreviation"] == team for c in e["competitions"][0]["competitors"]):
            return e
    return None


async def fetch_scores(client: httpx.AsyncClient) -> dict:
    schedule = await _sixers_schedule(client)
    nba = await _events(client, "basketball/nba/scoreboard")
    nfl = await _events(client, "football/nfl/scoreboard")

    finished = [e for e in schedule if e["competitions"][0]["status"]["type"]["state"] == "post"]
    sixers = _find(nba, "PHI") or (max(finished, key=_start) if finished else None)
    eagles = _find(nfl, "PHI")

    home = sorted(
        (
            e for e in schedule
            if e["competitions"][0]["status"]["type"]["state"] == "pre"
            and _side(e, "home")["team"]["abbreviation"] == "PHI"
        ),
        key=_start,
    )[:3]
    return {
        "sixers": _game(sixers, "PHI") if sixers else None,
        "eagles": _game(eagles, "PHI") if eagles else None,
        "next_home": [
            {
                "id": str(e["id"]),
                "start": _start(e),
                "opponent": _side(e, "away")["team"].get("shortDisplayName", "?"),
            }
            for e in home
        ],
    }
