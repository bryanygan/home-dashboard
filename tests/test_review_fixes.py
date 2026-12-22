import asyncio
import os
from datetime import datetime

import httpx
import pytest

from app import main
from app.cache import cache
from app.clock import tz
from app.config import settings
from app.services import homebridge, scores, timetable, transit
from tests.gtfs_fixture import LEG, public_zip
from tests.test_scores import LIVE, SCHEDULE, event, team


def client_for(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_refresh_started_before_a_write_cannot_undo_it(monkeypatch):
    monkeypatch.setattr(homebridge, "_light_names", {})

    def handler(request):
        homebridge.apply_state(["lamp"], False)  # the tap lands mid-refresh
        return httpx.Response(200, json=[
            {"uniqueId": "lamp", "type": "Lightbulb", "serviceName": "Lamp", "values": {"On": True}}
        ])

    async def go():
        async with client_for(handler) as c:
            return await homebridge.fetch_accessories(c)

    cache.set("lights", [])
    assert asyncio.run(go())[0]["on"] is False


def test_games_never_wait_for_a_download(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATA_DIR", str(tmp_path))
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(200, content=public_zip())

    async def go():
        async with client_for(handler) as c:
            with pytest.raises(Exception):
                await timetable.load(c, [LEG], refresh=False)
            await timetable.load(c, [LEG])
            os.utime(tmp_path / "timetable.json", (0, 0))
            return await timetable.load(c, [LEG], refresh=False)

    assert asyncio.run(go())["legs"]
    assert len(calls) == 1


def test_overlapping_loads_download_once(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATA_DIR", str(tmp_path))
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(200, content=public_zip())

    async def go():
        async with client_for(handler) as c:
            await asyncio.gather(*(timetable.load(c, [LEG]) for _ in range(3)))

    asyncio.run(go())
    assert len(calls) == 1


def test_failed_refresh_backs_off(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATA_DIR", str(tmp_path))
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(200, content=public_zip()) if len(calls) == 1 else httpx.Response(503)

    async def go():
        async with client_for(handler) as c:
            await timetable.load(c, [LEG])
            os.utime(tmp_path / "timetable.json", (0, 0))
            await timetable.load(c, [LEG])
            await timetable.load(c, [LEG])

    asyncio.run(go())
    assert len(calls) == 2


def test_failed_job_retries_within_a_minute(monkeypatch):
    waits = []

    async def fail():
        raise RuntimeError("no network yet")

    async def sleep(seconds):
        waits.append(seconds)
        raise asyncio.CancelledError

    monkeypatch.setattr(main.asyncio, "sleep", sleep)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(main._refresh_loop("weather_test", fail, 3600))
    assert waits == [60]


def scores_run(broken, clock=None):
    def handler(request):
        path = request.url.path
        if broken and broken in path:
            return httpx.Response(500)
        if path.endswith("/schedule"):
            return httpx.Response(200, json={"events": SCHEDULE})
        nfl = [event("7", "2026-12-21T18:00Z", "post", team("PHI", "home", "17"), team("SEA", "away", "25"))]
        return httpx.Response(200, json={"events": nfl if "/nfl/" in path else [LIVE]})

    async def go():
        async with client_for(handler) as c:
            return await scores.fetch_scores(c)

    return asyncio.run(go())


def reset_scores():
    scores._schedule = (0.0, None)
    scores._last.clear()


def test_one_espn_failure_keeps_the_rest():
    reset_scores()
    out = scores_run("/nfl/")
    assert out["sixers"]["id"] == "1" and out["next_home"] and out["eagles"] is None


def test_old_live_score_is_dropped_after_ten_minutes(monkeypatch):
    reset_scores()
    scores_run(None)
    assert scores_run("/nfl/")["eagles"]["id"] == "7"  # a brief blip keeps it
    later = scores.time.time() + 700
    monkeypatch.setattr(scores.time, "time", lambda: later)
    assert scores_run("/nfl/")["eagles"] is None


def test_all_espn_down_is_an_error():
    reset_scores()
    with pytest.raises(Exception):
        scores_run("/sports/")


def test_alerts_skip_expired_rank_severe_and_show_start(monkeypatch):
    monkeypatch.setattr(transit.clock, "now", lambda: datetime(2026, 12, 22, 12, 0, tzinfo=tz()))

    def alert(subject, severity, start, end, effect="MODIFIED_SERVICE"):
        return {"routes": ["L1"], "subject": subject, "severity": severity,
                "start": start, "end": end, "effect": effect}

    feed = [
        alert("Station closed", "INFO", "2026-09-05 00:01:00.000", None),
        alert("Old news", "SEVERE", "2026-12-01 00:00:00.000", "2026-12-02 00:00:00.000"),
        alert("Next week", "SEVERE", "2026-12-29 00:00:00.000", None),
        alert("Tunnel closed", "SEVERE", "2026-12-22 22:00:00.000", "2026-12-23 05:00:00.000"),
        alert("PECO", "WARNING", "2026-12-21 19:44:00", "2026-12-24 03:00:00", "DETOUR"),
    ]

    async def go():
        async with client_for(lambda r: httpx.Response(200, json=feed)) as c:
            return await transit._alerts(c, {"L1"})

    assert [a["text"] for a in asyncio.run(go())] == [
        "From 10 PM: Tunnel closed", "Detour: PECO", "Station closed",
    ]
