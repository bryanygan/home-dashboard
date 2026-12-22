import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.routes import session as session_routes

H = {"X-SmartPanel": "1"}


@pytest.fixture(autouse=True)
def config(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(settings, "DASHBOARD_PASSCODE", "open-sesame")
    monkeypatch.setattr(settings, "API_KEY", "")
    session_routes._failures.clear()


def login(client, code="open-sesame"):
    return client.post("/api/session", json={"passcode": code}, headers=H)


def test_open_when_nothing_set(monkeypatch):
    monkeypatch.setattr(settings, "DASHBOARD_PASSCODE", "")
    client = TestClient(app)
    assert client.get("/api/lights").status_code == 200
    assert client.get("/api/session").json() == {"required": False, "signed_in": True, "passcode": False}


def test_passcode_required():
    client = TestClient(app)
    assert client.get("/api/lights").status_code == 401
    assert client.get("/healthz").status_code == 200
    assert client.get("/api/session").json() == {"required": True, "signed_in": False, "passcode": True}


def test_right_passcode_signs_in():
    client = TestClient(app)
    reply = login(client)
    cookie = reply.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "open-sesame" not in cookie
    assert client.get("/api/lights").status_code == 200


def test_changed_passcode_signs_out(monkeypatch):
    client = TestClient(app)
    login(client)
    monkeypatch.setattr(settings, "DASHBOARD_PASSCODE", "new-code")
    assert client.get("/api/lights").status_code == 401


def test_lockout_after_five():
    client = TestClient(app)
    for _ in range(5):
        assert login(client, "nope").status_code == 401
    assert login(client).status_code == 429


def test_api_key_still_works(monkeypatch):
    monkeypatch.setattr(settings, "API_KEY", "script-key")
    client = TestClient(app)
    assert client.get("/api/lights", headers={"X-API-KEY": "script-key"}).status_code == 200
    assert client.get("/api/lights", headers={"X-API-KEY": "wrong"}).status_code == 401


def test_post_session_needs_header():
    reply = TestClient(app).post("/api/session", json={"passcode": "open-sesame"})
    assert reply.status_code == 403
