"""Spotify state and controls. Fetched only while a screen is asking."""
from __future__ import annotations

import asyncio
import logging
import time

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.config import settings
from app.safe import redact
from app.services import spotify

router = APIRouter(prefix="/api/spotify")
log = logging.getLogger("smartpanel")

ACTIONS = {"play", "pause", "next", "previous", "volume", "transfer"}
REUSE_SECONDS = 4.0
_state: dict = {}
_lock = asyncio.Lock()
_controls = 0  # an answer asked for before a control is out of date


def reset() -> None:
    global _lock
    _state.clear()
    _lock = asyncio.Lock()


class Command(BaseModel):
    device_id: str | None = None
    context_uri: str | None = Field(default=None, pattern=r"^spotify:")
    percent: int | None = Field(default=None, ge=0, le=100)


def _entry() -> dict:
    return {key: _state.get(key) for key in ("data", "updated_at", "error")}


@router.get("")
async def get_state(request: Request):
    if not settings.SPOTIFY_CLIENT_ID:
        return {"data": None, "updated_at": None, "error": "not set up"}
    async with _lock:  # two screens share one answer
        if time.monotonic() - _state.get("asked", -1e9) >= REUSE_SECONDS:
            before = _controls
            try:
                data = await spotify.snapshot(request.app.state.http)
                _state.update(data=data, updated_at=time.time(), error=None)
            except Exception as e:
                log.warning("Spotify failed: %s", redact(str(e) or type(e).__name__))
                _state["error"] = spotify.UNREACHABLE
            if before == _controls:
                _state["asked"] = time.monotonic()
        return _entry()


@router.post("/{action}")
async def send(action: str, request: Request, command: Command | None = None):
    global _controls
    if action not in ACTIONS or not settings.SPOTIFY_CLIENT_ID:
        raise HTTPException(status_code=404, detail="No such control")
    command = command or Command()
    if (action == "volume" and command.percent is None) or (action == "transfer" and not command.device_id):
        raise HTTPException(status_code=422, detail="Missing value")
    try:
        await spotify.control(request.app.state.http, action, command.device_id,
                              command.context_uri, command.percent)
    except spotify.SignedOut:
        raise HTTPException(status_code=409, detail="Sign in to Spotify on the mini PC")
    except spotify.SpotifyError as e:
        raise HTTPException(status_code=502, detail=str(e))
    finally:
        _controls += 1
        _state.pop("asked", None)  # the next look must be fresh
    return {"ok": True}
