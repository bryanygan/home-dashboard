import httpx
import pytest
from fastapi.testclient import TestClient

from app.cache import cache
from app.config import settings
from app.main import app
from app.services import homebridge

H = {"X-SmartPanel": "1"}


def acc(uid, type_, on):
    return {"uniqueId": uid, "type": type_, "serviceName": uid, "values": {"On": on}}


class Fake:
    def __init__(self, down=False):
        self.down = down
        self.puts = []

    def __call__(self, request):
        if self.down:
            raise httpx.ConnectError("refused")
        if request.method == "PUT":
            self.puts.append(request.url.path.rsplit("/", 1)[-1])
            return httpx.Response(200, json={})
        return httpx.Response(200, json=[acc("lamp", "Lightbulb", True)])


@pytest.fixture
def fake(monkeypatch):
    f = Fake()
    app.state.homebridge = httpx.AsyncClient(transport=httpx.MockTransport(f))
    monkeypatch.setattr(homebridge, "_light_names", {})
    cache.set("lights", [
        {"uniqueId": "lamp", "name": "Lamp", "type": "Lightbulb", "on": True},
        {"uniqueId": "fridge", "name": "Fridge", "type": "Outlet", "on": True},
    ])
    return f


def states():
    return {x["uniqueId"]: x["on"] for x in cache.get("lights")["data"]}


def test_toggle_updates_cache(fake):
    r = TestClient(app).post("/api/lights/lamp/toggle", headers=H)
    assert r.json()["on"] is False
    assert states()["lamp"] is False


def test_all_off_skips_unfiltered_outlets(fake):
    r = TestClient(app).post("/api/lights/all_off", headers=H)
    assert r.json()["success_ids"] == ["lamp"]
    assert fake.puts == ["lamp"]
    assert states() == {"lamp": False, "fridge": True}


def test_homebridge_down_returns_502_and_cache_unchanged(fake):
    fake.down = True
    r = TestClient(app).post("/api/lights/lamp/toggle", headers=H)
    assert r.status_code == 502
    assert states()["lamp"] is True


def test_post_without_header_is_403(fake):
    assert TestClient(app).post("/api/lights/lamp/toggle").status_code == 403
    assert fake.puts == []


def test_get_needs_no_header(fake):
    assert TestClient(app).get("/api/lights").status_code == 200
