import asyncio
from datetime import datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main
from app.cache import cache
from app.clock import tz
from app.config import settings
from app.services import todos

NOW = datetime(2026, 12, 22, 12, 0, tzinfo=tz())
H = {"X-SmartPanel": "1"}


@pytest.fixture(autouse=True)
def config(monkeypatch):
    monkeypatch.setattr(settings, "TODOIST_TOKEN", "tok")
    monkeypatch.setattr(todos.clock, "now", lambda: NOW)
    todos._done.clear()


def task(id_, date, priority=1):
    return {"id": id_, "content": id_, "due": {"date": date}, "priority": priority}


def fetch(pages):
    def handler(request):
        assert request.headers["authorization"] == "Bearer tok"
        assert request.url.params["query"] == "today | overdue"
        i = int(request.url.params.get("cursor", 0))
        return httpx.Response(200, json={"results": pages[i], "next_cursor": str(i + 1) if i + 1 < len(pages) else None})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await todos.fetch_todos(c)

    return asyncio.run(go())["items"]


def test_three_due_forms_sorted_across_pages():
    items = fetch([
        [task("day", "2026-12-22"), task("late-day", "2026-12-20")],
        [task("local", "2026-12-22T15:00:00"), task("utc", "2026-12-22T14:00:00Z"), task("urgent", "2026-12-22", 4)],
    ])
    assert [t["id"] for t in items] == ["late-day", "utc", "local", "urgent", "day"]
    by = {t["id"]: t for t in items}
    assert by["late-day"]["overdue"] and by["utc"]["overdue"] and not by["local"]["overdue"]
    assert by["local"]["has_time"] and not by["day"]["has_time"]


def call_complete(status):
    main.app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(status)))
    cache.set("todos", {"items": [{"id": "a"}, {"id": "b"}]})
    return TestClient(main.app).post("/api/todos/a/complete", headers=H)


def left():
    return [t["id"] for t in cache.get("todos")["data"]["items"]]


def test_completion_removes_from_cache_and_stale_fetch_stays_filtered():
    assert call_complete(204).status_code == 200
    assert left() == ["b"]
    assert [t["id"] for t in fetch([[task("a", "2026-12-22"), task("b", "2026-12-22")]])] == ["b"]


def test_failure_keeps_it():
    assert call_complete(500).status_code == 502
    assert left() == ["a", "b"]


def test_config_lists_only_configured(monkeypatch):
    monkeypatch.setattr(settings, "CANVAS_FEED_URL", "")
    monkeypatch.setattr(settings, "CALENDAR_URLS", ["https://x"])
    assert TestClient(main.app).get("/api/config").json() == {"panels": ["calendar", "todos"], "spotify": False}
