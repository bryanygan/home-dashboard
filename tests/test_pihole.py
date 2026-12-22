import asyncio

import httpx
import pytest

from app.config import settings
from app.services import pihole


@pytest.fixture(autouse=True)
def config(monkeypatch):
    monkeypatch.setattr(settings, "PIHOLE_URL", "http://pi.test")
    monkeypatch.setattr(settings, "PIHOLE_APP_PASSWORD", "s3cret-pass")
    pihole._sid = None


class Fake:
    def __init__(self, password_ok=True):
        self.logins = 0
        self.password_ok = password_ok
        self.valid = None

    def __call__(self, request):
        path = request.url.path
        if path == "/api/auth":
            if not self.password_ok:
                return httpx.Response(401, json={"session": {"valid": False, "sid": None}})
            self.logins += 1
            self.valid = f"sid{self.logins}"
            return httpx.Response(200, json={"session": {"valid": True, "sid": self.valid}})
        if request.headers.get("X-FTL-SID") != self.valid:
            return httpx.Response(401)
        if path == "/api/stats/summary":
            return httpx.Response(200, json={
                "queries": {"total": 12330, "blocked": 105, "percent_blocked": 0.9},
                "gravity": {"last_update": 1797000000},
            })
        return httpx.Response(200, json={"blocking": "enabled"})


def run(fake, times=1):
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(fake)) as c:
            return [await pihole.fetch_status(c) for _ in range(times)]
    return asyncio.run(go())


def test_maps_v6_fields():
    assert run(Fake())[0] == {
        "status": "enabled", "queries_today": 12330, "blocked_today": 105,
        "percent_blocked": 0.9, "gravity_last_updated": 1797000000,
    }


def test_reuses_session():
    fake = Fake()
    run(fake, times=2)
    assert fake.logins == 1


def test_reauths_on_401():
    fake = Fake()
    run(fake)
    fake.valid = "expired"
    assert run(fake)[0]["status"] == "enabled"
    assert fake.logins == 2


def test_wrong_password_raises():
    with pytest.raises(Exception) as err:
        run(Fake(password_ok=False))
    assert "s3cret-pass" not in str(err.value)
