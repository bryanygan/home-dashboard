import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.services import gcal, ics
from tests.ics_util import cal, ev


@pytest.fixture(autouse=True)
def config(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(settings, "DASHBOARD_PASSCODE", "open-sesame")
    monkeypatch.setattr(settings, "API_KEY", "")


@pytest.mark.parametrize("host", ["x/healthz?", "x/api/session?", "x/healthz#"])
def test_crafted_host_header_does_not_skip_sign_in(host):
    assert TestClient(app).get("/api/calendar", headers={"Host": host}).status_code == 401


def test_a_valid_api_key_counts_as_signed_in(monkeypatch):
    monkeypatch.setattr(settings, "DASHBOARD_PASSCODE", "")
    monkeypatch.setattr(settings, "API_KEY", "script-key")
    client = TestClient(app)
    out = client.get("/api/session", headers={"X-API-KEY": "script-key"}).json()
    assert out == {"required": True, "signed_in": True, "passcode": False}
    assert client.get("/api/session").json()["signed_in"] is False


def fetch(handler, url="https://calendar.example/basic.ics"):
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await ics.fetch(c, url)

    with pytest.raises(RuntimeError) as err:
        asyncio.run(go())
    return str(err.value)


def test_parse_error_never_quotes_the_feed():
    body = "BEGIN:VCALENDAR\r\nTherapy with Dr X\r\nEND:VCALENDAR\r\n"
    assert "Therapy" not in fetch(lambda r: httpx.Response(200, text=body))


def test_mistyped_link_never_quotes_the_link():
    assert "SECRET" not in fetch(lambda r: httpx.Response(200), "https://example.com:SECRETx/a.ics")


def test_expansion_error_never_quotes_the_feed(monkeypatch):
    def boom(calendar):
        raise ValueError("Therapy with Dr X")

    monkeypatch.setattr(gcal.recurring_ical_events, "of", boom)
    with pytest.raises(RuntimeError) as err:
        gcal.events([cal(ev("a", "b"))], gcal.clock.now())
    assert "Therapy" not in str(err.value)
