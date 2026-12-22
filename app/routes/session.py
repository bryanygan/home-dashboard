from __future__ import annotations

import time

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from app import session
from app.config import settings

router = APIRouter(prefix="/api")

_MAX_TRIES = 5
_LOCK_SECONDS = 60
_failures: dict[str, tuple[int, float]] = {}  # address -> (wrong tries, last one)


class Passcode(BaseModel):
    passcode: str


def _set_cookie(response: Response) -> None:
    response.set_cookie(
        session.COOKIE, session.token(), max_age=400 * 86400,
        httponly=True, samesite="strict",
    )


@router.get("/session")
async def status(request: Request, response: Response):
    required = bool(settings.DASHBOARD_PASSCODE or settings.API_KEY)
    signed_in = not required or session.valid(request.cookies.get(session.COOKIE))
    if required and signed_in:
        _set_cookie(response)  # renew, so a device in use stays signed in
    return {"required": required, "signed_in": signed_in}


@router.post("/session")
async def sign_in(body: Passcode, request: Request, response: Response):
    address = request.client.host if request.client else "?"
    count, last = _failures.get(address, (0, 0.0))
    if count >= _MAX_TRIES:
        if time.monotonic() - last < _LOCK_SECONDS:
            raise HTTPException(status_code=429, detail="Too many tries, wait a minute")
        count = 0
    if not settings.DASHBOARD_PASSCODE or not session.same(body.passcode, settings.DASHBOARD_PASSCODE):
        _failures[address] = (count + 1, time.monotonic())
        raise HTTPException(status_code=401, detail="Wrong passcode")
    _failures.pop(address, None)
    _set_cookie(response)
    return {"signed_in": True}
