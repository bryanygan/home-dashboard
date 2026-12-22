from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.cache import cache
from app.clock import tz
from app.config import settings
from app.main import app
from app.services import canvas
from tests.ics_util import cal, ev

NOW = datetime(2026, 12, 22, 12, 0, tzinfo=tz())
H = {"X-SmartPanel": "1"}


def due(uid, value, title="Lab 6 [CS-101]"):
    return ev(uid, title, f"DTSTART{value}")


def test_window_edges():
    feed = cal(
        due("event-assignment-past", ":20261222T160000Z"),  # 11 AM today
        due("event-assignment-today", ";VALUE=DATE:20261222"),
        due("event-assignment-week", ":20261229T170000Z"),  # exactly 7 days
        due("event-assignment-far", ":20261229T180000Z"),
    )
    assert [a["id"] for a in canvas.assignments(feed, NOW)] == ["event-assignment-today", "event-assignment-week"]


def test_events_excluded_and_course_split():
    feed = cal(due("event-calendar-event-1", ":20261223T170000Z"), due("event-assignment-2", ":20261223T170000Z"))
    [a] = canvas.assignments(feed, NOW)
    assert (a["title"], a["course"], a["all_day"]) == ("Lab 6", "CS-101", False)


def test_hide_then_undo(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATA_DIR", str(tmp_path))
    cache.set("canvas", [{"id": "event-assignment-1"}])
    client = TestClient(app)
    ids = lambda: [a["id"] for a in client.get("/api/canvas").json()["data"]]
    client.post("/api/canvas/event-assignment-1/hide", headers=H)
    assert ids() == []
    client.delete("/api/canvas/event-assignment-1/hide", headers=H)
    assert ids() == ["event-assignment-1"]
