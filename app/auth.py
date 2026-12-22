from __future__ import annotations

from fastapi import HTTPException, Request

from app.config import settings


async def verify_api_key(request: Request) -> None:
    """Require X-SmartPanel on writes, and X-API-KEY when one is configured."""
    # A custom header forces a CORS preflight, so other websites can't send writes.
    if request.method not in ("GET", "HEAD") and request.headers.get("X-SmartPanel") != "1":
        raise HTTPException(status_code=403, detail="Missing X-SmartPanel header")
    if not settings.API_KEY:
        return  # auth disabled
    # Always allow healthz without auth
    if request.url.path == "/healthz":
        return
    key = request.headers.get("X-API-KEY", "")
    if key != settings.API_KEY:
        raise HTTPException(status_code=401, detail="Invalid or missing API key")
