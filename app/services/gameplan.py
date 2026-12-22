"""When to leave for a Sixers home game, and which games you're going to."""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta

from app.clock import tz
from app.config import settings
from app.services import timetable

ARRIVE_EARLY = timedelta(minutes=30)
TRANSFER = timedelta(minutes=5)


def _result(l, b, now: datetime, walk: timedelta, late: bool) -> dict:
    leave = l.dep - walk
    return {
        "l_departs": l.dep.timestamp(),
        "b_departs": b.dep.timestamp(),
        "arrive": b.arr.timestamp(),
        "leave_by": leave.timestamp(),
        "leave_now": late or leave < now,
    }


def plan(tt: dict, tip: datetime, now: datetime, walk_min: int) -> dict | None:
    walk = timedelta(minutes=walk_min)
    day = tip.astimezone(tz()).date()
    l_rides = timetable.rides_on(tt, timetable.GAME_L, day)
    b_rides = timetable.rides_on(tt, timetable.GAME_B, day)

    # Latest B that arrives early enough, and the latest L that connects to it
    for b in reversed([r for r in b_rides if r.arr <= tip - ARRIVE_EARLY]):
        feeders = [r for r in l_rides if r.arr + TRANSFER <= b.dep]
        if not feeders:
            continue
        if feeders[-1].dep - walk >= now:
            return _result(feeders[-1], b, now, walk, late=False)
        break

    # Too late for that: the next trains that can still be caught
    for l in (r for r in l_rides if r.dep >= now + walk):
        b = next((r for r in b_rides if r.dep >= l.arr + TRANSFER), None)
        if b:
            return _result(l, b, now, walk, late=True)
    return None


def _path() -> str:
    return os.path.join(settings.DATA_DIR, "going.json")


def going_ids() -> set[str]:
    try:
        with open(_path(), encoding="utf-8") as f:
            return set(json.load(f))
    except (OSError, ValueError, TypeError):
        return set()


def set_going(game_id: str, going: bool) -> None:
    ids = going_ids()
    ids.add(game_id) if going else ids.discard(game_id)
    os.makedirs(settings.DATA_DIR, exist_ok=True)
    with open(_path(), "w", encoding="utf-8") as f:
        json.dump(sorted(ids), f)


def describe(games: list[dict], tt: dict | None, now: datetime, walk_min: int) -> list[dict]:
    """Add going / today / plan to upcoming home games."""
    going = going_ids()
    out = []
    for g in games:
        tip = datetime.fromtimestamp(g["start"], tz())
        today = tip.date() == now.astimezone(tz()).date()
        is_going = g["id"] in going
        out.append({
            **g,
            "going": is_going,
            "today": today,
            # Once the game has started there is nothing left to plan
            "plan": plan(tt, tip, now, walk_min) if is_going and today and tt and now < tip else None,
        })
    return out
