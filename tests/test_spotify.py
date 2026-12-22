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


# --- controls and routes -------------------------------------------------
from fastapi.testclient import TestClient

from app import main
from app.routes import spotify as routes

H = {"X-SmartPanel": "1"}


@pytest.mark.parametrize("args,method,path,query,body", [
    (("play", "pc"), "PUT", "/v1/me/player/play", {"device_id": "pc"}, None),
    (("play", "pc", "spotify:playlist:x"), "PUT", "/v1/me/player/play", {"device_id": "pc"}, {"context_uri": "spotify:playlist:x"}),
    (("pause",), "PUT", "/v1/me/player/pause", {}, None),
    (("next",), "POST", "/v1/me/player/next", {}, None),
    (("previous",), "POST", "/v1/me/player/previous", {}, None),
    (("volume", None, None, 30), "PUT", "/v1/me/player/volume", {"volume_percent": "30"}, None),
    (("transfer", "ph"), "PUT", "/v1/me/player", {}, {"device_ids": ["ph"]}),
])
def test_controls_send_the_right_request(args, method, path, query, body):
    signed_in()
    fake = Fake()
    run(fake, lambda c: spotify.control(c, *args))
    sent = fake.requests[-1]
    assert (sent.method, sent.url.path, dict(sent.url.params)) == (method, path, query)
    assert (json.loads(sent.content) if sent.content else None) == body


@pytest.fixture
def web(monkeypatch):
    signed_in()
    routes.reset()

    def build(fake):
        main.app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(fake))
        return TestClient(main.app)

    return build


@pytest.mark.parametrize("status,detail", [
    (404, "Open Spotify on your PC or phone"),
    (403, "Spotify won't allow that here"),
    (429, "Spotify is busy, try again"),
    (500, "Couldn't reach Spotify"),
])
def test_control_failure_messages(web, status, detail):
    client = web(Fake(api=lambda r: httpx.Response(status)))
    resp = client.post("/api/spotify/play", headers=H, json={"device_id": "gone"})
    assert (resp.status_code, resp.json()["detail"]) == (502, detail)


def test_signed_out_control_is_409(web, tmp_path):
    (tmp_path / "spotify.json").unlink()
    assert web(Fake()).post("/api/spotify/next", headers=H).status_code == 409


def test_bad_action_percent_and_uri_rejected(web):
    fake = Fake()
    client = web(fake)
    assert client.post("/api/spotify/delete", headers=H).status_code == 404
    assert client.post("/api/spotify/volume", headers=H, json={"percent": 101}).status_code == 422
    assert client.post("/api/spotify/volume", headers=H).status_code == 422
    assert client.post("/api/spotify/transfer", headers=H).status_code == 422
    assert client.post("/api/spotify/play", headers=H, json={"context_uri": "http://x"}).status_code == 422
    assert fake.requests == []


def test_get_is_reused_until_a_control(web):
    fake = Fake(devices=[PC])
    client = web(fake)
    states = lambda: sum(r.url.path == "/v1/me/player/devices" for r in fake.requests)
    assert client.get("/api/spotify").json()["data"]["status"] == "ok"
    client.get("/api/spotify")
    assert states() == 1
    assert client.post("/api/spotify/next", headers=H).status_code == 200
    client.get("/api/spotify")
    assert states() == 2


def test_get_keeps_last_data_on_failure(web, monkeypatch):
    broken = []
    client = web(Fake(devices=[PC], api=lambda r: httpx.Response(500) if broken else None))
    first = client.get("/api/spotify").json()
    broken.append(1)
    monkeypatch.setattr(routes, "REUSE_SECONDS", 0)
    later = client.get("/api/spotify").json()
    assert later["data"] == first["data"] and later["updated_at"] == first["updated_at"]
    assert later["error"] == "Couldn't reach Spotify"
    assert "access-1" not in json.dumps(later) and "api.spotify.com" not in json.dumps(later)


def test_config_reports_spotify(web, monkeypatch):
    client = web(Fake())
    assert client.get("/api/config").json()["spotify"] is True
    monkeypatch.setattr(settings, "SPOTIFY_CLIENT_ID", "")
    assert client.get("/api/config").json()["spotify"] is False
    assert client.get("/api/spotify").json()["data"] is None


def test_controls_need_header_and_signin(web, monkeypatch):
    fake = Fake()
    client = web(fake)
    assert client.post("/api/spotify/next").status_code == 403
    monkeypatch.setattr(settings, "DASHBOARD_PASSCODE", "1234")
    assert client.post("/api/spotify/next", headers=H).status_code == 401
    assert client.get("/api/spotify").status_code == 401
    assert fake.requests == []


def test_tap_during_a_poll_is_not_overwritten_by_the_old_state(web):
    playing = [True]

    async def scenario():
        gate, waiting = asyncio.Event(), asyncio.Event()

        async def handler(request):
            path = request.url.path
            if path == "/v1/me/player/pause":
                playing[0] = False
                return httpx.Response(204)
            answer = Fake(player={"is_playing": playing[0], "device": PC}, devices=[PC])(request)
            if path == "/v1/me/player/devices" and not waiting.is_set():
                waiting.set()
                await gate.wait()  # the poll is still out when the tap arrives
            return answer

        main.app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://hub") as hub:
            poll = asyncio.create_task(hub.get("/api/spotify"))
            await waiting.wait()
            await hub.post("/api/spotify/pause", headers=H)
            gate.set()
            await poll
            return (await hub.get("/api/spotify")).json()

    web(Fake())
    assert asyncio.run(scenario())["data"]["playing"] is False


def test_failed_save_keeps_the_new_token_and_saves_it_later(monkeypatch):
    signed_in(at=1000.0)
    real = spotify.save_token

    def locked(*args):
        raise OSError("locked")

    monkeypatch.setattr(spotify, "save_token", locked)
    used = []

    def token(request):
        used.append(parse_qs(request.content.decode())["refresh_token"][0])
        n = len(used) + 1
        return httpx.Response(200, json={"access_token": f"access-{n}", "expires_in": 0, "refresh_token": f"refresh-{n}"})

    async def scenario(client):
        await spotify.access_token(client)
        await spotify.access_token(client)
        monkeypatch.setattr(spotify, "save_token", real)
        await spotify.access_token(client)

    run(Fake(token=token), scenario)
    assert used == ["refresh-1", "refresh-2", "refresh-3"]
    assert spotify.read_token() == {"refresh_token": "refresh-4", "authorized_at": 1000.0}


def test_refresh_does_not_overwrite_a_new_sign_in():
    signed_in()

    def token(request):
        spotify.save_token("from-script", 5000.0)
        return httpx.Response(200, json={"access_token": "access-1", "expires_in": 0, "refresh_token": "refresh-2"})

    run(Fake(token=token), spotify.access_token)
    assert spotify.read_token() == {"refresh_token": "from-script", "authorized_at": 5000.0}
    fake = Fake()
    run(fake, spotify.access_token)
    assert parse_qs(fake.tokens()[0].content.decode())["refresh_token"] == ["from-script"]
