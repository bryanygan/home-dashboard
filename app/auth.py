from __future__ import annotations

from fastapi import HTTPException, Request

from app import session
from app.config import settings

# Reachable signed out: the health check, and signing in itself
_OPEN_PATHS = {"/healthz", "/api/session"}


async def verify_api_key(request: Request) -> None:
    """Require X-SmartPanel on writes, and a sign-in or API key when configured."""
    # A custom header forces a CORS preflight, so other websites can't send writes.
    if request.method not in ("GET", "HEAD") and request.headers.get("X-SmartPanel") != "1":
        raise HTTPException(status_code=403, detail="Missing X-SmartPanel header")
    if not settings.API_KEY and not settings.DASHBOARD_PASSCODE:
        return
    # The routed path: request.url is built from the Host header, which callers control
    if request.scope["path"] in _OPEN_PATHS:
        return
    if settings.API_KEY and session.same(request.headers.get("X-API-KEY", ""), settings.API_KEY):
        return
    if session.valid(request.cookies.get(session.COOKIE)):
        return
    raise HTTPException(status_code=401, detail="Sign in required")
