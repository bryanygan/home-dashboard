"""Your day: events, coursework and tasks."""
from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request

from app import store
from app.cache import cache
from app.config import settings
from app.services import todos

router = APIRouter(prefix="/api")


def panels() -> list[str]:
    """Only sources that are set up get a job and a panel."""
    configured = {
        "calendar": settings.CALENDAR_URLS,
        "canvas": settings.CANVAS_FEED_URL,
        "todos": settings.TODOIST_TOKEN,
    }
    return [name for name, value in configured.items() if value]


@router.get("/config")
async def get_config():
    return {"panels": panels(), "spotify": bool(settings.SPOTIFY_CLIENT_ID)}


@router.get("/calendar")
async def get_calendar():
    return cache.get("calendar")


@router.get("/canvas")
async def get_canvas():
    entry = cache.get("canvas")
    if entry["data"] is not None:
        hidden = store.read_ids("canvas_hidden")
        entry["data"] = [a for a in entry["data"] if a["id"] not in hidden]
    return entry


@router.post("/canvas/{item_id}/hide")
async def hide(item_id: str):
    store.set_id("canvas_hidden", item_id, True)
    return {"id": item_id, "hidden": True}


@router.delete("/canvas/{item_id}/hide")
async def unhide(item_id: str):
    store.set_id("canvas_hidden", item_id, False)
    return {"id": item_id, "hidden": False}


@router.get("/todos")
async def get_todos():
    return cache.get("todos")


@router.post("/todos/{task_id}/complete")
async def complete_todo(task_id: str, request: Request):
    try:
        await todos.complete(request.app.state.http, quote(task_id, safe=""))
    except Exception:
        raise HTTPException(status_code=502, detail="Couldn't reach Todoist")
    return {"id": task_id, "completed": True}
