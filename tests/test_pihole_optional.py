import asyncio

import pytest
from fastapi.testclient import TestClient

from app import main
from app.cache import cache
from app.config import settings


def jobs_started(monkeypatch, password):
    monkeypatch.setenv("HOMEBRIDGE_URL", "http://homebridge.test")
    started = []

    async def record(key, *args, **kwargs):
        started.append(key)

    monkeypatch.setattr(main, "_refresh_loop", record)
    monkeypatch.setattr(settings, "PIHOLE_APP_PASSWORD", password)
    cache._store.pop("pihole", None)
    with TestClient(main.app) as client:
        client.get("/healthz")
        pihole = client.get("/api/pihole").json()
    return started, pihole


def test_blank_password_turns_pihole_off(monkeypatch):
    started, pihole = jobs_started(monkeypatch, "")
    assert "pihole" not in started and "lights" in started
    # The page stays quiet for this exact value
    assert pihole["error"] == "not yet fetched"


def test_password_turns_pihole_on(monkeypatch):
    assert "pihole" in jobs_started(monkeypatch, "app-password")[0]
