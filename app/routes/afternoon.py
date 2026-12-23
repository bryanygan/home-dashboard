"""The afternoon card: posting history and projects to pick up."""
from __future__ import annotations

import time
from datetime import date, timedelta

from fastapi import APIRouter

from app import clock, store
from app.cache import cache
from app.config import settings

router = APIRouter(prefix="/api")
_POSTED = "tiktok_posted"  # ISO dates, ticked by hand
_IDEAS_EXPIRE = 6 * 3600  # if event-tracker stops answering


def history(days: set[str], today: date) -> dict:
    posted = sorted(date.fromisoformat(d) for d in days if d <= today.isoformat())
    streak = 0
    day = today if today in posted else today - timedelta(days=1)  # today isn't over yet
    while day in posted:
        streak += 1
        day -= timedelta(days=1)
    return {
        "posted_today": today in posted,
        "days_since": (today - posted[-1]).days if posted else None,
        "streak": streak,
    }


def _tracker() -> tuple[list, set[str]]:
    """(current ideas, dates it has a post logged for)"""
    entry = cache.get("tracker") if settings.EVENT_TRACKER_URL else {"data": None}
    if not entry["data"]:
        return [], set()
    fresh = time.time() - entry["updated_at"] < _IDEAS_EXPIRE
    return (entry["data"]["ideas"] if fresh else []), set(entry["data"]["posted"])


def _history() -> dict:
    return history(store.read_ids(_POSTED) | _tracker()[1], clock.now().date())


@router.get("/afternoon")
async def get_afternoon():
    projects = cache.get("projects")["data"] if settings.GITHUB_USER else None
    return {"tiktok": _history(), "projects": projects or [], "ideas": _tracker()[0]}


@router.post("/posted")
async def posted():
    store.set_id(_POSTED, clock.now().date().isoformat(), True)
    return _history()


@router.delete("/posted")
async def not_posted():
    store.set_id(_POSTED, clock.now().date().isoformat(), False)
    return _history()
