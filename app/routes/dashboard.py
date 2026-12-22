from __future__ import annotations

from fastapi import APIRouter

from app.cache import cache

router = APIRouter(prefix="/api")


@router.get("/departures")
async def get_departures():
    return cache.get("departures")
