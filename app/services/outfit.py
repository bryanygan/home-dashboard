"""Fixed rules for what to wear."""
from __future__ import annotations

from datetime import datetime

SNOW_CODES = {71, 73, 75, 77, 85, 86}

# (feels-like upper bound °F, layers)
_BANDS = [
    (25, ["heavy coat", "hat", "gloves"]),
    (40, ["warm coat", "hoodie"]),
    (55, ["jacket"]),
    (68, ["light layer"]),
    (80, ["t-shirt"]),
]


def _clock(iso: str) -> str:
    return datetime.fromisoformat(iso).strftime("%I %p").lstrip("0")


def advise(
    feels_like_f: float | None, wind_mph: float | None, hourly: list[dict]
) -> tuple[list[str], str | None]:
    """Return (things to wear, one optional warning)."""
    if feels_like_f is None:
        return [], None
    wear = list(next((w for top, w in _BANDS if feels_like_f < top), ["shorts", "t-shirt"]))
    note = None

    wet = next((h for h in hourly if (h.get("precip_probability") or 0) >= 50), None)
    if wet:
        snow = wet.get("code") in SNOW_CODES
        wear += ["waterproof boots"] if snow else ["umbrella", "waterproof shoes"]
        note = f"{'Snow' if snow else 'Rain'} after {_clock(wet['time'])}"
    elif (wind_mph or 0) >= 20 and feels_like_f < 55:
        note = "Windy, zip up"
    return wear, note
