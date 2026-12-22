import asyncio
from datetime import datetime

import httpx
import pytest

from app.clock import tz
from app.services import gcal, ics
from tests.ics_util import cal, ev

NOW = datetime(2026, 12, 22, 8, 0, tzinfo=tz())  # a Tuesday
NY = "TZID=America/New_York"


def titles(*events):
    return [e["title"] for e in gcal.events([cal(*events)], NOW)["today"]]


def weekly(*extra):
    return ev("w", "Lab", f"DTSTART;{NY}:20261201T100000", f"DTEND;{NY}:20261201T110000",
              "RRULE:FREQ=WEEKLY", *extra)


def test_weekly_repeat():
    assert titles(weekly()) == ["Lab"]


def test_moved_instance():
    moved = ev("w", "Lab moved", f"RECURRENCE-ID;{NY}:20261222T100000",
               f"DTSTART;{NY}:20261222T140000", f"DTEND;{NY}:20261222T150000")
    out = gcal.events([cal(weekly(), moved)], NOW)["today"]
    assert [e["title"] for e in out] == ["Lab moved"]
    assert out[0]["start"] == datetime(2026, 12, 22, 14, tzinfo=tz()).timestamp()


def test_cancelled_instance():
    gone = ev("w", "Lab", f"RECURRENCE-ID;{NY}:20261222T100000",
              f"DTSTART;{NY}:20261222T100000", "STATUS:CANCELLED")
    assert titles(weekly(), gone) == []
    assert titles(weekly(f"EXDATE;{NY}:20261222T100000")) == []


def test_all_day():
    out = gcal.events([cal(ev("a", "Break", "DTSTART;VALUE=DATE:20261220",
                              "DTEND;VALUE=DATE:20261224"))], NOW)["today"]
    assert out[0]["all_day"] is True


def test_utc_evening_lands_on_the_local_day():
    late = ev("l", "Call", "DTSTART:20261223T030000Z", "DTEND:20261223T040000Z")  # 10 PM on the 22nd
    early = ev("e", "Yesterday", "DTSTART:20261222T010000Z", "DTEND:20261222T020000Z")  # 8 PM on the 21st
    assert titles(late, early) == ["Call"]


def test_tomorrow_first_is_the_first_timed_event():
    a = ev("1", "Later", f"DTSTART;{NY}:20261223T130000", f"DTEND;{NY}:20261223T140000")
    b = ev("2", "First", f"DTSTART;{NY}:20261223T090000", f"DTEND;{NY}:20261223T100000")
    c = ev("3", "Holiday", "DTSTART;VALUE=DATE:20261223", "DTEND;VALUE=DATE:20261224")
    assert gcal.events([cal(a, b, c)], NOW)["tomorrow_first"]["title"] == "First"


@pytest.mark.parametrize("status,body", [(200, "<html>sign in</html>"), (404, "")])
def test_html_instead_of_calendar_raises_without_url(status, body):
    async def go():
        transport = httpx.MockTransport(lambda r: httpx.Response(status, text=body))
        async with httpx.AsyncClient(transport=transport) as c:
            await ics.fetch(c, "https://calendar.example/SECRET/basic.ics")

    with pytest.raises(RuntimeError) as err:
        asyncio.run(go())
    assert "SECRET" not in str(err.value)
