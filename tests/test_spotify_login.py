import asyncio
import base64
import hashlib
import socket
import threading
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from app.config import settings
from scripts import spotify_login as login


@pytest.fixture(autouse=True)
def config(monkeypatch):
    monkeypatch.setattr(settings, "SPOTIFY_CLIENT_ID", "cid")


def test_challenge_is_hash_of_verifier():
    verifier, challenge = login.pkce_pair()
    assert 43 <= len(verifier) <= 128
    digest = hashlib.sha256(verifier.encode()).digest()
    assert challenge == base64.urlsafe_b64encode(digest).decode().rstrip("=")


def test_authorize_url():
    url = urlsplit(login.authorize_url("cid", "chal", "st"))
    assert (url.netloc, url.path) == ("accounts.spotify.com", "/authorize")
    assert {k: v[0] for k, v in parse_qs(url.query).items()} == {
        "client_id": "cid", "response_type": "code", "redirect_uri": "http://127.0.0.1:8888/callback",
        "scope": "user-read-playback-state user-modify-playback-state playlist-read-private",
        "code_challenge_method": "S256", "code_challenge": "chal", "state": "st",
    }


def exchange(handler):
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await login.exchange(c, "the-code", "ver")

    return asyncio.run(go())


def test_exchange_sends_no_secret():
    def handler(request):
        assert "authorization" not in request.headers
        assert {k: v[0] for k, v in parse_qs(request.content.decode()).items()} == {
            "grant_type": "authorization_code", "code": "the-code", "code_verifier": "ver",
            "client_id": "cid", "redirect_uri": "http://127.0.0.1:8888/callback",
        }
        return httpx.Response(200, json={"refresh_token": "r"})

    assert exchange(handler) == "r"


def test_callback_needs_matching_state():
    assert login.code_from("/callback?code=abc&state=st", "st") == "abc"
    for path in ("/callback?code=abc&state=other", "/callback?error=access_denied&state=st", "/favicon.ico"):
        assert login.code_from(path, "st") is None


def test_an_idle_browser_connection_does_not_block_sign_in(monkeypatch):
    opened = []

    def browser(url):
        def visit():
            idle = socket.create_connection(("127.0.0.1", 8888))  # browsers open spares
            try:
                opened.append(httpx.get("http://127.0.0.1:8888/callback?code=abc&state=st", timeout=15).status_code)
            finally:
                idle.close()

        threading.Thread(target=visit, daemon=True).start()

    monkeypatch.setattr(login.webbrowser, "open", browser)
    started = time.monotonic()
    result = []
    worker = threading.Thread(target=lambda: result.append(login.wait_for_code("st", "http://x", 20)), daemon=True)
    worker.start()
    worker.join(12)
    assert result == ["abc"] and time.monotonic() - started < 12
