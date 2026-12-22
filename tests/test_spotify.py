import asyncio
import json
import time
from urllib.parse import parse_qs

import httpx
import pytest

from app.config import settings
from app.services import spotify


@pytest.fixture(autouse=True)
def config(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "SPOTIFY_CLIENT_ID", "cid")
    monkeypatch.setattr(settings, "SPOTIFY_PLAYLISTS", [])
    monkeypatch.setattr(settings, "DATA_DIR", str(tmp_path))
    spotify.reset()


def signed_in(at=None):
    spotify.save_token("refresh-1", at or time.time())


class Fake:
    """Stand-in for Spotify's account and API hosts."""

    def __init__(self, player=None, devices=(), playlists=(), token=None, api=None):
        self.player, self.devices, self.playlists = player, list(devices), list(playlists)
        self.token, self.api = token, api
        self.requests = []

    def __call__(self, request):
        self.requests.append(request)
        path = request.url.path
        if request.url.host == "accounts.spotify.com":
            if self.token:
                return self.token(request)
            return httpx.Response(200, json={"access_token": "access-1", "expires_in": 3600, "refresh_token": "refresh-2"})
        if self.api and (answer := self.api(request)) is not None:
            return answer
        assert request.headers["authorization"].startswith("Bearer access-")
        if path == "/v1/me/player" and request.method == "GET":
            return httpx.Response(200, json=self.player) if self.player else httpx.Response(204)
        if path == "/v1/me/player/devices":
            return httpx.Response(200, json={"devices": self.devices})
        if path == "/v1/me/playlists":
            return httpx.Response(200, json={"items": self.playlists})
        return httpx.Response(204)

    def tokens(self):
        return [r for r in self.requests if r.url.host == "accounts.spotify.com"]


def run(fake, work):
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(fake)) as client:
            return await work(client)

    return asyncio.run(go())


PC = {"id": "pc", "name": "Desk PC", "is_active": True, "volume_percent": 40, "supports_volume": True}
PHONE = {"id": "ph", "name": "Phone", "is_active": False, "volume_percent": 100, "supports_volume": False}
TRACK = {
    "name": "Song", "duration_ms": 200000, "artists": [{"name": "A"}, {"name": "B"}],
    "album": {"images": [{"url": "big", "width": 640}, {"url": "mid", "width": 300}, {"url": "tiny", "width": 64}]},
}


def test_refresh_keeps_authorized_at_and_saves_rotated_token():
    signed_in(at=1000.0)
    fake = Fake()
    assert run(fake, spotify.access_token) == "access-1"
    assert spotify.read_token() == {"refresh_token": "refresh-2", "authorized_at": 1000.0}
    form = parse_qs(fake.tokens()[0].content.decode())
    assert form == {"grant_type": ["refresh_token"], "refresh_token": ["refresh-1"], "client_id": ["cid"]}


def test_concurrent_requests_refresh_once():
    signed_in()
    fake = Fake()

    async def both(client):
        return await asyncio.gather(spotify.access_token(client), spotify.access_token(client))

    assert run(fake, both) == ["access-1", "access-1"]
    assert len(fake.tokens()) == 1


def test_invalid_grant_is_signed_out():
    signed_in()
    fake = Fake(token=lambda r: httpx.Response(400, json={"error": "invalid_grant"}))

    async def twice(client):
        return [await spotify.snapshot(client), await spotify.snapshot(client)]

    assert [s["status"] for s in run(fake, twice)] == ["signed_out", "signed_out"]
    assert len(fake.tokens()) == 1


def test_signing_in_again_recovers_without_a_restart():
    signed_in()
    run(Fake(token=lambda r: httpx.Response(400, json={"error": "invalid_grant"})), spotify.snapshot)
    spotify.save_token("fresh", time.time())
    assert run(Fake(), spotify.snapshot)["status"] == "ok"


def test_network_error_is_not_signed_out():
    signed_in()

    def down(request):
        raise httpx.ConnectError("down")

    with pytest.raises(httpx.ConnectError):
        run(Fake(token=down), spotify.snapshot)
    assert run(Fake(), spotify.snapshot)["status"] == "ok"


@pytest.mark.parametrize("content", [None, "{not json", "[]", "{}"])
def test_missing_or_damaged_token_file_is_signed_out(tmp_path, content):
    if content is not None:
        (tmp_path / "spotify.json").write_text(content)
    fake = Fake()
    assert run(fake, spotify.snapshot)["status"] == "signed_out"
    assert fake.requests == []


def test_snapshot_playing():
    signed_in()
    fake = Fake(
        player={"is_playing": True, "progress_ms": 5000, "item": TRACK, "device": PC},
        devices=[PC, PHONE], playlists=[{"uri": f"spotify:playlist:{i}", "name": f"P{i}"} for i in range(6)],
    )
    s = run(fake, spotify.snapshot)
    assert s["status"] == "ok" and s["playing"] and s["expires_in_days"] == 183
    assert s["track"] == {"title": "Song", "artist": "A, B", "art": "mid", "progress_ms": 5000, "duration_ms": 200000}
    assert s["device"] == {"id": "pc", "name": "Desk PC", "volume": 40}
    assert s["devices"] == [{"id": "pc", "name": "Desk PC", "active": True}, {"id": "ph", "name": "Phone", "active": False}]
    assert [p["name"] for p in s["playlists"]] == ["P0", "P1", "P2", "P3"]
    assert "access-1" not in json.dumps(s) and "refresh" not in json.dumps(s)


def test_snapshot_nothing_playing():
    signed_in()
    s = run(Fake(devices=[PHONE]), spotify.snapshot)
    assert (s["playing"], s["track"], s["device"]) == (False, None, None)


@pytest.mark.parametrize("item,title", [
    (None, None),
    ({"name": "Episode", "duration_ms": 1, "show": {"name": "Pod"}, "images": [{"url": "e", "width": 300}]}, "Episode"),
    ({"name": "Local", "duration_ms": 1, "artists": [], "album": {"images": []}}, "Local"),
])
def test_snapshot_ad_or_episode_without_album(item, title):
    signed_in()
    s = run(Fake(player={"is_playing": True, "item": item, "device": PC}), spotify.snapshot)
    assert s["playing"] and (s["track"] or {}).get("title") == title


def test_volume_none_when_unsupported():
    signed_in()
    s = run(Fake(player={"is_playing": False, "item": TRACK, "device": PHONE}), spotify.snapshot)
    assert s["device"]["volume"] is None


def test_days_left():
    assert spotify.days_left(0, 0) == 183
    assert spotify.days_left(0, 183 * 86400) == 0
    assert spotify.days_left(0, 400 * 86400) == 0


def test_configured_playlists_skip_ones_that_fail(monkeypatch):
    signed_in()
    monkeypatch.setattr(settings, "SPOTIFY_PLAYLISTS", [
        "https://open.spotify.com/playlist/abc?si=x", "spotify:playlist:gone", "def",
    ])

    def api(request):
        name = request.url.path.rsplit("/", 1)[-1]
        if request.url.path.startswith("/v1/playlists/"):
            if name == "gone":
                return httpx.Response(404)
            return httpx.Response(200, json={"uri": f"spotify:playlist:{name}", "name": name.upper()})

    fake = Fake(api=api)

    async def twice(client):
        await spotify.snapshot(client)
        return await spotify.snapshot(client)

    assert [p["name"] for p in run(fake, twice)["playlists"]] == ["ABC", "DEF"]
    assert sum(r.url.path.startswith("/v1/playlists/") for r in fake.requests) == 3  # cached


def test_expired_access_token_is_renewed_once():
    signed_in()
    seen = []

    def api(request):
        if request.url.path == "/v1/me/player/devices":
            seen.append(1)
            if len(seen) == 1:
                return httpx.Response(401)

    fake = Fake(api=api)
    assert run(fake, spotify.snapshot)["status"] == "ok"
    assert len(fake.tokens()) == 2
