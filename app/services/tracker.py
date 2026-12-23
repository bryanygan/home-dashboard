"""Video ideas and logged posts from event-tracker, running on the same PC."""
from __future__ import annotations

from datetime import datetime

import httpx

from app import clock
from app.config import settings

# Its stages that still want a video
ACTIVE = {"new", "shortlisted", "review", "needs_refresh", "approved", "filmed"}


def _epoch(value: str | None) -> float | None:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp() if value else None


async def fetch_tracker(client: httpx.AsyncClient) -> dict:
    base = settings.EVENT_TRACKER_URL.rstrip("/")

    async def get(path: str):
        resp = await client.get(f"{base}{path}", timeout=30.0)  # it scores every idea on each request
        resp.raise_for_status()
        return resp.json()

    queue = await get("/api/queue")
    ideas = [
        {"text": (i.get("draft") or {}).get("hook") or i["title"], "post_by": _epoch(i.get("post_by"))}
        for i in queue["items"] if i.get("stage") in ACTIVE
    ]
    posted = {
        datetime.fromtimestamp(_epoch(p["posted_at"]), clock.tz()).date().isoformat()
        for p in await get("/api/posts") if p.get("posted_at")
    }
    return {"ideas": ideas[:15], "posted": sorted(posted)}
