"""Open-Meteo weather + sunset client (no API key required)."""
from __future__ import annotations

import logging

import httpx

from app.config import settings
from app.services import outfit

log = logging.getLogger(__name__)

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"


def c_to_f(celsius: float | None) -> float | None:
    """Convert Celsius to Fahrenheit. Returns None if input is None."""
    if celsius is None:
        return None
    return round(celsius * 9 / 5 + 32, 1)


async def fetch_today(client: httpx.AsyncClient) -> dict:
    """Fetch today's weather summary + sunrise/sunset in Fahrenheit."""
    params = {
        "latitude": settings.WEATHER_LAT,
        "longitude": settings.WEATHER_LON,
        "current": "temperature_2m,apparent_temperature,wind_speed_10m,weather_code",
        "hourly": "precipitation_probability,weather_code",
        "daily": (
            "temperature_2m_max,temperature_2m_min,"
            "precipitation_probability_max,sunrise,sunset"
        ),
        "timezone": settings.TZ,
        "forecast_days": "2",
        "wind_speed_unit": "mph",
    }
    resp = await client.get(OPEN_METEO_URL, params=params)
    resp.raise_for_status()
    data = resp.json()

    daily = data.get("daily", {})
    current = data.get("current", {})
    hourly = data.get("hourly", {})

    def day(key: str, i: int):
        values = daily.get(key) or []
        return values[i] if i < len(values) else None

    # The next 12 hours, starting with the current one
    this_hour = (current.get("time") or "")[:13]
    hours = [
        {"time": t, "precip_probability": p, "code": c}
        for t, p, c in zip(
            hourly.get("time", []),
            hourly.get("precipitation_probability", []),
            hourly.get("weather_code", []),
        )
        if t[:13] >= this_hour
    ][:12]

    feels = c_to_f(current.get("apparent_temperature"))
    wind = current.get("wind_speed_10m")
    wear, note = outfit.advise(feels, wind, hours)

    return {
        "current_temp_f": c_to_f(current.get("temperature_2m")),
        "feels_like_f": feels,
        "wind_mph": wind,
        "code": current.get("weather_code"),
        "high_f": c_to_f(day("temperature_2m_max", 0)),
        "low_f": c_to_f(day("temperature_2m_min", 0)),
        "precip_probability": day("precipitation_probability_max", 0),
        "sunrise": day("sunrise", 0),
        "sunset": day("sunset", 0),
        "hourly": hours,
        "tomorrow": {
            "high_f": c_to_f(day("temperature_2m_max", 1)),
            "low_f": c_to_f(day("temperature_2m_min", 1)),
            "precip_probability": day("precipitation_probability_max", 1),
        },
        "wear": wear,
        "note": note,
    }
