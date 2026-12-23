import asyncio
from datetime import date, datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main
from app.cache import cache
from app.clock import tz
from app.config import settings
from app.routes import afternoon
from app.services import projects

H = {"X-SmartPanel": "1"}
NOW = datetime(2026, 12, 22, 14, 0, tzinfo=tz())


@pytest.fixture(autouse=True)
def config(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(settings, "GITHUB_USER", "someone")
    monkeypatch.setattr(afternoon.clock, "now", lambda: NOW)


@pytest.mark.parametrize("days,expected", [
    ([], (False, None, 0)),
    (["2026-12-22"], (True, 0, 1)),
    (["2026-12-21", "2026-12-20"], (False, 1, 2)),  # streak still alive until midnight
    (["2026-12-22", "2026-12-21", "2026-12-19"], (True, 0, 2)),
    (["2026-12-18"], (False, 4, 0)),
])
def test_posting_history(days, expected):
    got = afternoon.history(set(days), date(2026, 12, 22))
    assert (got["posted_today"], got["days_since"], got["streak"]) == expected


def test_posted_is_remembered_and_can_be_undone():
    client = TestClient(main.app)
    assert client.post("/api/posted").status_code == 403
    assert client.post("/api/posted", headers=H).json()["posted_today"] is True
    assert client.get("/api/afternoon").json()["tiktok"]["posted_today"] is True
    assert client.delete("/api/posted", headers=H).json()["posted_today"] is False


def test_projects_skip_forks_and_archived():
    def handler(request):
        assert request.url.path == "/users/someone/repos"
        assert request.url.params["sort"] == "pushed"
        repo = lambda name, **extra: {"name": name, "pushed_at": "2026-12-01T12:00:00Z", "fork": False, "archived": False, **extra}
        return httpx.Response(200, json=[repo("mine"), repo("copy", fork=True), repo("old", archived=True),
                                         repo("never", pushed_at=None)])

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await projects.fetch_projects(c)

    assert asyncio.run(go()) == [{"name": "mine", "pushed_at": 1796126400.0}]


def test_afternoon_lists_projects_only_when_set_up(monkeypatch):
    cache.set("projects", [{"name": "mine", "pushed_at": 1.0}])
    client = TestClient(main.app)
    assert client.get("/api/afternoon").json()["projects"] == [{"name": "mine", "pushed_at": 1.0}]
    monkeypatch.setattr(settings, "GITHUB_USER", "")
    assert client.get("/api/afternoon").json()["projects"] == []
