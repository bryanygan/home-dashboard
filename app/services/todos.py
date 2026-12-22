"""Todoist tasks due today or overdue."""
from __future__ import annotations

import time
from datetime import datetime, time as clock_time

import httpx

from app import clock
from app.cache import cache
from app.config import settings

API = "https://api.todoist.com/api/v1"
# Completed here recently: a fetch already in flight must not bring them back
_done: dict[str, float] = {}
_HIDE_FOR = 120


def _headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {settings.TODOIST_TOKEN}"}


def _item(task: dict, now: datetime) -> dict:
    raw = (task.get("due") or {}).get("date")
    due, has_time, overdue = None, False, False
    if raw:
        has_time = "T" in raw
        when = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if not has_time:
            when = datetime.combine(when.date(), clock_time(), clock.tz())
        elif not when.tzinfo:
            when = when.replace(tzinfo=clock.tz())
        due = when.timestamp()
        overdue = when < now if has_time else when.date() < now.date()
    return {
        "id": str(task["id"]), "content": task.get("content", ""), "due": due,
        "has_time": has_time, "overdue": overdue, "priority": task.get("priority", 1),
    }


def _not_done(items: list[dict]) -> list[dict]:
    cutoff = time.monotonic() - _HIDE_FOR
    return [i for i in items if _done.get(i["id"], cutoff - 1) < cutoff]


async def fetch_todos(client: httpx.AsyncClient) -> dict:
    params = {"query": "today | overdue", "limit": 200}
    tasks: list[dict] = []
    for _ in range(10):  # far more than a screen can show
        resp = await client.get(f"{API}/tasks/filter", params=params, headers=_headers(), timeout=10.0)
        resp.raise_for_status()
        page = resp.json()
        tasks += page.get("results", [])
        if not page.get("next_cursor"):
            break
        params = {**params, "cursor": page["next_cursor"]}
    now = clock.now()
    items = [_item(t, now) for t in tasks]
    # Overdue first (oldest first), then timed tasks, then the rest by priority (4 is most urgent)
    items.sort(key=lambda i: (
        0 if i["overdue"] else 1 if i["has_time"] else 2,
        i["due"] if i["overdue"] or i["has_time"] else 0,
        -i["priority"],
    ))
    return {"items": _not_done(items)}


async def complete(client: httpx.AsyncClient, task_id: str) -> None:
    resp = await client.post(f"{API}/tasks/{task_id}/close", headers=_headers(), timeout=10.0)
    resp.raise_for_status()
    _done[task_id] = time.monotonic()
    data = cache.get("todos")["data"]
    if data:
        data["items"] = _not_done(data["items"])
