from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from app.config import settings


def tz() -> ZoneInfo:
    return ZoneInfo(settings.TZ)


def now() -> datetime:
    return datetime.now(tz())
