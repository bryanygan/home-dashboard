import asyncio
import os
from datetime import date, datetime

import httpx

from app.clock import tz
from app.config import settings
from app.services import timetable
from tests.gtfs_fixture import LEG, public_zip

TT = timetable.build(public_zip(), [LEG])


def at(d, h, m=0):
    return datetime(2026, 12, d, h, m, tzinfo=tz())


def trips(day):
    return [r.trip_id for r in timetable.rides_on(TT, LEG, date(2026, 12, day))]


def test_weekday_vs_saturday_service():
    assert trips(21) == ["t1", "late"]
    assert trips(26) == ["s1"]


def test_calendar_dates_add_and_remove():
    assert trips(25) == ["h1"]


def test_time_past_midnight():
    ride = timetable.upcoming(TT, LEG, at(22, 0, 50), 1)[0]
    assert ride.trip_id == "late" and ride.dep == at(22, 1, 10) and ride.arr == at(22, 1, 15)


def test_direction_requires_from_before_to():
    assert "back" not in trips(21)


def test_failed_download_keeps_old(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATA_DIR", str(tmp_path))
    ok = httpx.MockTransport(lambda r: httpx.Response(200, content=public_zip()))
    down = httpx.MockTransport(lambda r: httpx.Response(503))

    async def go(transport):
        async with httpx.AsyncClient(transport=transport) as c:
            return await timetable.load(c, [LEG])

    first = asyncio.run(go(ok))
    os.utime(tmp_path / "timetable.json", (0, 0))  # make it old
    assert asyncio.run(go(down))["legs"] == first["legs"]
