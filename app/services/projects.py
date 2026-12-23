"""Your own GitHub repos, most recently worked on first."""
from __future__ import annotations

from datetime import datetime
from urllib.parse import quote

import httpx

from app.config import settings


async def fetch_projects(client: httpx.AsyncClient) -> list[dict]:
    resp = await client.get(
        f"https://api.github.com/users/{quote(settings.GITHUB_USER, safe='')}/repos",
        params={"sort": "pushed", "per_page": 30, "type": "owner"},
        headers={"User-Agent": "SmartPanel", "Accept": "application/vnd.github+json"},
        timeout=10.0,
    )
    resp.raise_for_status()
    return [
        {"name": r["name"], "pushed_at": datetime.fromisoformat(r["pushed_at"].replace("Z", "+00:00")).timestamp()}
        for r in resp.json()
        if r.get("pushed_at") and not r.get("fork") and not r.get("archived")
    ]
