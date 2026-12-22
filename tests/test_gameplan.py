import asyncio
from datetime import datetime

import pytest

from app.clock import tz
from app.config import settings
from app.services import gameplan
from app.services.timetable import GAME_B, GAME_L


def secs(h, m):
    return h * 3600 + m * 60


def rows(prefix, ride_min, times):
    return [["wk", f"{prefix}{h}{m}", secs(h, m), secs(h, m) + ride_min * 60] for h, m in times]


TT = {
    "legs": {
        GAME_L: rows("l", 2, [(17, 40), (17, 50), (18, 0), (18, 10), (18, 40)]),
        GAME_B: rows("b", 14, [(17, 50), (18, 0), (18, 10), (18, 20), (18, 50)]),
    },
    "calendar": {"wk": {"days": "1111111", "start": "20261201", "end": "20270228"}},
    "exceptions": {},
}


def at(h, m, d=23):
    return datetime(2026, 12, d, h, m, tzinfo=tz())


def test_latest_trains_that_arrive_30_early():
    p = gameplan.plan(TT, at(19, 0), at(12, 0), 8)
    # arrive by 18:30: B 18:10 (18:24); L 18:00 + 2 ride + 5 transfer makes it
    assert p == {
        "l_departs": at(18, 0).timestamp(), "b_departs": at(18, 10).timestamp(),
        "arrive": at(18, 24).timestamp(), "leave_by": at(17, 52).timestamp(), "leave_now": False,
    }


def test_leave_now_when_late():
    p = gameplan.plan(TT, at(19, 0), at(18, 20), 8)
    assert p["leave_now"] is True
    assert p["l_departs"] == at(18, 40).timestamp() and p["b_departs"] == at(18, 50).timestamp()


def test_no_service_returns_none():
    empty = {**TT, "legs": {GAME_L: [], GAME_B: []}}
    assert gameplan.plan(empty, at(19, 0), at(12, 0), 8) is None


def test_going_survives_reload(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATA_DIR", str(tmp_path))
    gameplan.set_going("1", True)
    gameplan.set_going("2", True)
    gameplan.set_going("2", False)
    assert gameplan.going_ids() == {"1"}


def test_today_is_local_date(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATA_DIR", str(tmp_path))
    # 7 PM Eastern on the 23rd is 00:00 UTC on the 24th
    game = {"id": "9", "start": at(19, 0).timestamp(), "opponent": "Rockets"}
    gameplan.set_going("9", True)
    out = gameplan.describe([game], TT, at(12, 0), 8)[0]
    assert out["today"] is True and out["going"] is True and out["plan"]["leave_now"] is False
