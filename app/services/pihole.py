"""Pi-hole v6 API client."""
from __future__ import annotations

import httpx

from app.config import settings

# One session is reused: Pi-hole v6 limits how many can exist at once.
_sid: str | None = None


async def _login(client: httpx.AsyncClient) -> None:
    global _sid
    resp = await client.post(
        f"{settings.PIHOLE_URL}/api/auth",
        json={"password": settings.PIHOLE_APP_PASSWORD},
    )
    if resp.status_code == 401:
        raise RuntimeError("Pi-hole rejected the app password")
    resp.raise_for_status()
    _sid = resp.json()["session"]["sid"]


async def _get(client: httpx.AsyncClient, path: str) -> dict:
    url = f"{settings.PIHOLE_URL}{path}"
    if _sid is None and settings.PIHOLE_APP_PASSWORD:
        await _login(client)
    resp = await client.get(url, headers={"X-FTL-SID": _sid} if _sid else {})
    if resp.status_code == 401:
        await _login(client)
        resp = await client.get(url, headers={"X-FTL-SID": _sid or ""})
    resp.raise_for_status()
    return resp.json()


async def fetch_status(client: httpx.AsyncClient) -> dict:
    """Fetch Pi-hole summary stats and whether blocking is on."""
    summary = await _get(client, "/api/stats/summary")
    blocking = await _get(client, "/api/dns/blocking")
    queries = summary.get("queries", {})
    return {
        "status": blocking.get("blocking", "unknown"),
        "queries_today": int(queries.get("total", 0)),
        "blocked_today": int(queries.get("blocked", 0)),
        "percent_blocked": float(queries.get("percent_blocked", 0.0)),
        "gravity_last_updated": summary.get("gravity", {}).get("last_update"),
    }
