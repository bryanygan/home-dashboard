import asyncio
import time
from datetime import datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main
from app.cache import cache
from app.clock import tz
from app.config import settings
from app.routes import afternoon
from app.services import tracker

H = {"X-SmartPanel": "1"}
NOW = datetime(2026, 12, 22, 14, 0, tzinfo=tz())


@pytest.fixture(autouse=True)
def config(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(settings, "EVENT_TRACKER_URL", "http://127.0.0.1:8765")
    monkeypatch.setattr(afternoon.clock, "now", lambda: NOW)
    cache._store.pop("tracker", None)


def item(title, stage="new", hook=None, post_by=None):
    return {"title": title, "stage": stage, "post_by": post_by, "draft": {"hook": hook} if hook else None}


def fetch(items, posts=()):
    def handler(request):
        assert request.method == "GET" and request.url.host == "127.0.0.1"
        body = {"items": items} if request.url.path == "/api/queue" else list(posts)
        return httpx.Response(200, json=body)

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await tracker.fetch_tracker(c)

    return asyncio.run(go())


def test_active_ideas_in_their_order_hook_first():
    got = fetch([
        item("Show A", hook="You need to hear this", post_by="2026-12-24T17:00:00+00:00"),
        item("Old", stage="expired"), item("Later", stage="snoozed"), item("Done", stage="posted"),
        item("Show B", stage="approved"),
    ])
    assert got["ideas"] == [
        {"text": "You need to hear this", "post_by": 1798131600.0},
        {"text": "Show B", "post_by": None},
    ]


def test_long_queue_is_trimmed():
    assert len(fetch([item(str(i)) for i in range(60)])["ideas"]) == 15


def test_a_post_logged_today_counts_by_local_date():
    fetched = fetch([], [{"posted_at": "2026-12-23T01:30:00+00:00"}, {"posted_at": "2026-12-21T15:00:00+00:00"}])
    assert fetched["posted"] == ["2026-12-21", "2026-12-22"]  # 8:30pm on the 22nd in Philadelphia
    cache.set("tracker", fetched)
    client = TestClient(main.app)
    body = client.get("/api/afternoon").json()
    assert body["tiktok"] == {"posted_today": True, "days_since": 0, "streak": 2}
    # Un-ticking can't remove what the tracker says happened
    assert client.delete("/api/posted", headers=H).json()["posted_today"] is True


def test_old_ideas_are_dropped_but_posts_still_count():
    cache.set("tracker", {"ideas": [{"text": "x", "post_by": None}], "posted": ["2026-12-22"]})
    client = TestClient(main.app)
    assert client.get("/api/afternoon").json()["ideas"] == [{"text": "x", "post_by": None}]
    cache._store["tracker"].updated_at = time.time() - 7 * 3600
    body = client.get("/api/afternoon").json()
    assert body["ideas"] == [] and body["tiktok"]["posted_today"] is True


@pytest.mark.parametrize("url,cached", [("", True), ("http://127.0.0.1:8765", False)])
def test_no_tracker_means_no_ideas(monkeypatch, url, cached):
    if cached:
        cache.set("tracker", {"ideas": [{"text": "x", "post_by": None}], "posted": ["2026-12-22"]})
    monkeypatch.setattr(settings, "EVENT_TRACKER_URL", url)
    body = TestClient(main.app).get("/api/afternoon").json()
    assert body["ideas"] == [] and body["tiktok"]["posted_today"] is False
