"""Sign in to Spotify once (and again every six months). Run on the mini PC:

    venv\\Scripts\\python scripts\\spotify_login.py
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import os
import secrets
import sys
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.config import settings  # noqa: E402
from app.services import spotify  # noqa: E402

REDIRECT = "http://127.0.0.1:8888/callback"
SCOPES = "user-read-playback-state user-modify-playback-state playlist-read-private"


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode()).digest()
    return verifier, base64.urlsafe_b64encode(digest).decode().rstrip("=")


def authorize_url(client_id: str, challenge: str, state: str) -> str:
    return f"{spotify.ACCOUNTS}/authorize?" + urlencode({
        "client_id": client_id, "response_type": "code", "redirect_uri": REDIRECT, "scope": SCOPES,
        "code_challenge_method": "S256", "code_challenge": challenge, "state": state,
    })


def code_from(path: str, state: str) -> str | None:
    url = urlsplit(path)
    query = parse_qs(url.query)
    if url.path != "/callback" or query.get("state") != [state]:
        return None
    return query.get("code", [None])[0]


async def exchange(client: httpx.AsyncClient, code: str, verifier: str) -> str:
    resp = await client.post(f"{spotify.ACCOUNTS}/api/token", data={
        "grant_type": "authorization_code", "code": code, "code_verifier": verifier,
        "client_id": settings.SPOTIFY_CLIENT_ID, "redirect_uri": REDIRECT,
    })
    resp.raise_for_status()
    return resp.json()["refresh_token"]


def wait_for_code(state: str, url: str, timeout: float = 300) -> str:
    result: dict = {}

    class Handler(BaseHTTPRequestHandler):
        timeout = 5  # a browser's spare, silent connection must not block the real one

        def do_GET(self):
            result["code"] = code_from(self.path, state)
            self.send_response(200 if result["code"] else 400)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"Signed in. You can close this tab." if result["code"]
                             else b"Sign-in did not finish.")

        def log_message(self, *args):  # the address holds the one-time code
            pass

    deadline = time.monotonic() + timeout
    with HTTPServer(("127.0.0.1", 8888), Handler) as server:
        server.timeout = 5
        print("Opening Spotify in your browser. If nothing opens, visit:\n" + url)
        webbrowser.open(url)
        while not result.get("code") and time.monotonic() < deadline:
            server.handle_request()
    if not result.get("code"):
        sys.exit("No sign-in received. Run this again.")
    return result["code"]


async def run(code: str, verifier: str) -> str:
    async with httpx.AsyncClient(timeout=20.0) as client:
        return await exchange(client, code, verifier)


def main() -> None:
    os.chdir(ROOT)  # the hub reads data/ from here
    if not settings.SPOTIFY_CLIENT_ID:
        sys.exit("Put SPOTIFY_CLIENT_ID in .env first.")
    verifier, challenge = pkce_pair()
    state = secrets.token_urlsafe(16)
    code = wait_for_code(state, authorize_url(settings.SPOTIFY_CLIENT_ID, challenge, state))
    spotify.save_token(asyncio.run(run(code, verifier)), time.time())
    print("Saved. The dashboard picks it up within a few seconds.")


if __name__ == "__main__":
    main()
