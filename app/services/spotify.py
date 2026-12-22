"""Spotify: the saved sign-in, what's playing, and the controls."""
from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import re
import time

import httpx

from app.config import settings

log = logging.getLogger("smartpanel")

ACCOUNTS = "https://accounts.spotify.com"
API = "https://api.spotify.com/v1"
SIGN_IN_DAYS = 183  # Spotify ends a sign-in six months after it was made

_access: dict = {}
_playlists: dict = {}
_lock = asyncio.Lock()


class SignedOut(Exception):
    """No usable sign-in: the script on the mini PC has to be run."""


def reset() -> None:
    global _lock
    _access.clear()
    _playlists.clear()
    _lock = asyncio.Lock()


def _path() -> str:
    return os.path.join(settings.DATA_DIR, "spotify.json")


def save_token(refresh_token: str, authorized_at: float) -> None:
    os.makedirs(settings.DATA_DIR, exist_ok=True)
    temp = _path() + ".tmp"
    with open(temp, "w", encoding="utf-8") as f:
        json.dump({"refresh_token": refresh_token, "authorized_at": authorized_at}, f)
    os.replace(temp, _path())  # never leave half a token behind


def read_token() -> dict | None:
    try:
        with open(_path(), encoding="utf-8") as f:
            data = json.load(f)
        return {"refresh_token": str(data["refresh_token"]), "authorized_at": float(data["authorized_at"])}
    except (OSError, ValueError, TypeError, KeyError):
        return None


def days_left(authorized_at: float, now: float) -> int:
    return max(0, math.ceil(SIGN_IN_DAYS - (now - authorized_at) / 86400))


def _persist(refresh_token: str, authorized_at: float) -> bool:
    try:
        save_token(refresh_token, authorized_at)
        return True
    except OSError as e:
        log.warning("Couldn't save the Spotify token, will retry: %s", type(e).__name__)
        return False


async def access_token(client: httpx.AsyncClient) -> str:
    # One at a time: Spotify retires the old refresh token when it issues a new one
    async with _lock:
        saved = read_token()
        if not saved:
            raise SignedOut()
        # "disk" is what the file held when we last looked; anything else there is a new sign-in
        disk = saved["refresh_token"]
        known = _access.get("disk") == disk
        refresh = _access["refresh"] if known else disk
        if known:
            if _access.get("rejected"):
                raise SignedOut()
            if refresh != disk and _persist(refresh, saved["authorized_at"]):
                _access["disk"] = disk = refresh
            if time.monotonic() < _access["until"]:
                return _access["token"]
        resp = await client.post(f"{ACCOUNTS}/api/token", data={
            "grant_type": "refresh_token", "refresh_token": refresh, "client_id": settings.SPOTIFY_CLIENT_ID,
        }, timeout=10.0)
        if resp.status_code == 400 and "invalid_grant" in resp.text:
            _access.clear()
            _access.update(disk=disk, refresh=refresh, rejected=True)
            log.warning("Spotify sign-in has ended; run scripts/spotify_login.py")
            raise SignedOut()
        resp.raise_for_status()
        body = resp.json()
        rotated = body.get("refresh_token") or refresh
        _access.clear()
        _access.update(disk=disk, refresh=rotated, token=body["access_token"],
                       until=time.monotonic() + body.get("expires_in", 3600) - 60)
        now_on_disk = read_token()
        # Leave the file alone if the sign-in script replaced it while we were asking
        unchanged = now_on_disk and now_on_disk["refresh_token"] == disk
        if rotated != disk and unchanged and _persist(rotated, saved["authorized_at"]):
            _access["disk"] = rotated
        return _access["token"]


async def call(client: httpx.AsyncClient, method: str, path: str, **kwargs) -> httpx.Response:
    for attempt in (1, 2):
        token = await access_token(client)
        resp = await client.request(
            method, f"{API}{path}", headers={"Authorization": f"Bearer {token}"}, timeout=10.0, **kwargs
        )
        if resp.status_code != 401 or attempt == 2:
            break
        if _access.get("token") == token:
            _access["until"] = 0
    resp.raise_for_status()
    return resp


def _art(images: list | None) -> str | None:
    """The smallest picture that still looks sharp."""
    images = sorted(images or [], key=lambda i: i.get("width") or 0)
    for image in images:
        if (image.get("width") or 0) >= 300:
            return image.get("url")
    return images[-1].get("url") if images else None


def _track(player: dict) -> dict | None:
    item = player.get("item")
    if not item:
        return None  # an ad, or a private session
    album = item.get("album") or {}
    artists = ", ".join(a.get("name", "") for a in item.get("artists") or [])
    return {
        "title": item.get("name", ""),
        "artist": artists or (item.get("show") or {}).get("name", ""),
        "art": _art(album.get("images") or item.get("images")),
        "progress_ms": player.get("progress_ms") or 0,
        "duration_ms": item.get("duration_ms") or 0,
    }


def _playlist_id(value: str) -> str:
    return re.split(r"[:/]", value.split("?")[0].rstrip("/"))[-1]


async def _favorites(client: httpx.AsyncClient) -> list[dict]:
    if _playlists and time.monotonic() < _playlists["until"]:
        return _playlists["items"]
    found = []
    if settings.SPOTIFY_PLAYLISTS:
        for value in settings.SPOTIFY_PLAYLISTS:
            try:
                resp = await call(client, "GET", f"/playlists/{_playlist_id(value)}", params={"fields": "uri,name"})
                found.append(resp.json())
            except httpx.HTTPStatusError as e:
                log.warning("Spotify playlist %s: %s", _playlist_id(value), e.response.status_code)
    else:
        resp = await call(client, "GET", "/me/playlists", params={"limit": 4})
        found = [p for p in resp.json().get("items") or [] if p]
    items = [{"uri": p["uri"], "name": p.get("name", "")} for p in found[:4]]
    _playlists.update(items=items, until=time.monotonic() + 600)
    return items


def _signed_out() -> dict:
    return {"status": "signed_out", "expires_in_days": None, "playing": False, "track": None,
            "device": None, "devices": [], "playlists": []}


async def snapshot(client: httpx.AsyncClient) -> dict:
    try:
        resp = await call(client, "GET", "/me/player", params={"additional_types": "track,episode"})
        player = resp.json() if resp.status_code == 200 else {}
        devices = (await call(client, "GET", "/me/player/devices")).json().get("devices") or []
        playlists = await _favorites(client)
    except SignedOut:
        return _signed_out()
    device = player.get("device")
    return {
        "status": "ok",
        "expires_in_days": days_left(read_token()["authorized_at"], time.time()),
        "playing": bool(player.get("is_playing")),
        "track": _track(player),
        "device": {
            "id": device.get("id"), "name": device.get("name", ""),
            "volume": device.get("volume_percent") if device.get("supports_volume") else None,
        } if device else None,
        "devices": [
            {"id": d["id"], "name": d.get("name", ""), "active": bool(d.get("is_active"))}
            for d in devices if d.get("id") and not d.get("is_restricted")
        ],
        "playlists": playlists,
    }


class SpotifyError(Exception):
    """A control failed; the message is for the screen."""


_MESSAGES = {
    404: "Open Spotify on your PC or phone",
    403: "Spotify won't allow that here",
    429: "Spotify is busy, try again",
}
UNREACHABLE = "Couldn't reach Spotify"


async def control(
    client: httpx.AsyncClient,
    action: str,
    device_id: str | None = None,
    context_uri: str | None = None,
    percent: int | None = None,
) -> None:
    device = {"device_id": device_id} if device_id else {}
    method, path, kwargs = {
        "play": ("PUT", "/me/player/play", {"params": device}),
        "pause": ("PUT", "/me/player/pause", {"params": device}),
        "next": ("POST", "/me/player/next", {"params": device}),
        "previous": ("POST", "/me/player/previous", {"params": device}),
        "volume": ("PUT", "/me/player/volume", {"params": {**device, "volume_percent": percent}}),
        "transfer": ("PUT", "/me/player", {"json": {"device_ids": [device_id]}}),
    }[action]
    if action == "play" and context_uri:
        kwargs["json"] = {"context_uri": context_uri}
    try:
        await call(client, method, path, **kwargs)
    except httpx.HTTPStatusError as e:
        raise SpotifyError(_MESSAGES.get(e.response.status_code, UNREACHABLE)) from None
    except httpx.HTTPError:
        raise SpotifyError(UNREACHABLE) from None
