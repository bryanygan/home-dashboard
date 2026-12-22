import asyncio
from datetime import datetime

import httpx
import pytest

from app.clock import tz
from app.config import settings
from app.services import transit

NOW = datetime(2026, 12, 21, 8, 0, tzinfo=tz())  # Monday


def secs(h, m):
    return h * 3600 + m * 60


TT = {
    "legs": {
        "L1:21532:1392": [["wk", "l-soon", secs(8, 3), secs(8, 5)], ["wk", "l1", secs(8, 16), secs(8, 18)]],
        "T1:20643:283": [["wk", "t1", secs(8, 18), secs(8, 26)]],
    },
    "calendar": {"wk": {"days": "1111100", "start": "20261201", "end": "20270228"}},
    "exceptions": {},
}


@pytest.fixture(autouse=True)
def config(monkeypatch):
    monkeypatch.setattr(settings, "TRANSIT_LEGS", list(TT["legs"]))
    monkeypatch.setattr(settings, "WALK_MINUTES", 8)

    async def load(client, legs=None):
        return TT

    monkeypatch.setattr(transit.timetable, "load", load)
    monkeypatch.setattr(transit.clock, "now", lambda: NOW)


def run(trips=None, alerts=None):
    def handler(request):
        if "alerts" in request.url.path:
            return httpx.Response(200, json=alerts or [])
        if trips is None:
            return httpx.Response(503)
        route = request.url.params["route_id"]
        return httpx.Response(200, json=[t for t in trips if t["route_id"] == route])

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await transit.fetch_departures(c)

    return asyncio.run(go())


def by_route(result):
    return {d["route"]: d for d in result["departures"]}


def at(h, m):
    return datetime(2026, 12, 21, h, m, tzinfo=tz()).timestamp()


def test_live_delay_shifts_trolley():
    t = by_route(run([{"route_id": "T1", "trip_id": "t1", "delay": 3}]))["T1"]
    assert t["time"] == at(8, 21) and t["live"] is True and t["to"] == "13th St"


def test_l_is_never_live():
    d = by_route(run([{"route_id": "L1", "trip_id": "l1", "delay": 5}]))["L"]
    assert d["time"] == at(8, 16) and d["live"] is False and d["to"] == "15th St"


def test_998_ignored():
    t = by_route(run([{"route_id": "T1", "trip_id": "t1", "delay": 998}]))["T1"]
    assert t["time"] == at(8, 18) and t["live"] is False


def test_live_feed_down_falls_back_to_timetable():
    assert by_route(run(None))["T1"]["time"] == at(8, 18)


def test_skips_departures_you_cannot_reach():
    times = [d["time"] for d in run([])["departures"]]
    assert at(8, 3) not in times and times == sorted(times)


def test_no_departures_is_empty_list(monkeypatch):
    monkeypatch.setattr(transit.clock, "now", lambda: datetime(2027, 6, 1, tzinfo=tz()))
    assert run([])["departures"] == []


def test_alerts_only_for_shown_routes_without_html():
    alerts = [
        {"routes": ["L1"], "subject": "<p>Delays on the L</p>"},
        {"routes": ["FOX"], "subject": "Elsewhere"},
    ]
    assert run([], alerts)["alerts"] == [{"route": "L", "text": "Delays on the L"}]


def test_trolleys_do_not_crowd_out_the_l(monkeypatch):
    legs = {f"T{i}:20643:283": [["wk", f"x{i}", secs(8, 9 + i), secs(8, 20)]] for i in range(1, 6)}
    legs["L1:21532:1392"] = [["wk", "l9", secs(8, 40), secs(8, 42)]]
    monkeypatch.setattr(settings, "TRANSIT_LEGS", list(legs))
    monkeypatch.setitem(TT, "legs", legs)
    routes = [d["route"] for d in run([])["departures"]]
    assert routes == ["T1", "T2", "L"]
