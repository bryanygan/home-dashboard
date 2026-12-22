from __future__ import annotations

from fastapi import APIRouter, Request

from app import clock
from app.cache import cache
from app.config import settings
from app.services import gameplan, timetable

router = APIRouter(prefix="/api")


@router.get("/departures")
async def get_departures():
    return cache.get("departures")


@router.get("/scores")
async def get_scores():
    return cache.get("scores")


@router.get("/games")
async def get_games(request: Request):
    games = (cache.get("scores")["data"] or {}).get("next_home", [])
    try:
        tt = await timetable.load(request.app.state.http, refresh=False)
    except Exception:
        tt = None  # still list the games, just without a plan
    return gameplan.describe(games, tt, clock.now(), settings.WALK_MINUTES)


@router.post("/games/{game_id}/going")
async def add_going(game_id: str):
    gameplan.set_going(game_id, True)
    return {"id": game_id, "going": True}


@router.delete("/games/{game_id}/going")
async def remove_going(game_id: str):
    gameplan.set_going(game_id, False)
    return {"id": game_id, "going": False}
