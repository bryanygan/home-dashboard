import asyncio

import httpx

from app.services import weather


def test_fetch_today_parses_tomorrow_and_hourly():
    seen = {}

    def handler(request):
        seen.update(request.url.params)
        times = [f"2026-12-22T{h:02d}:00" for h in range(24)] + [f"2026-12-23T{h:02d}:00" for h in range(24)]
        return httpx.Response(200, json={
            "current": {"time": "2026-12-22T08:15", "temperature_2m": 1.0,
                        "apparent_temperature": -2.0, "wind_speed_10m": 9.0, "weather_code": 3},
            "hourly": {"time": times, "precipitation_probability": [0] * 15 + [70] * 33,
                       "weather_code": [61] * 48},
            "daily": {"temperature_2m_max": [5.0, 3.0], "temperature_2m_min": [-1.0, -4.0],
                      "precipitation_probability_max": [70, 10],
                      "sunrise": ["2026-12-22T07:18", "x"], "sunset": ["2026-12-22T16:40", "y"]},
        })

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await weather.fetch_today(c)

    w = asyncio.run(go())
    assert seen["forecast_days"] == "2" and seen["wind_speed_unit"] == "mph"
    assert w["current_temp_f"] == 33.8 and w["feels_like_f"] == 28.4
    assert w["tomorrow"] == {"high_f": 37.4, "low_f": 24.8, "precip_probability": 10}
    assert len(w["hourly"]) == 12 and w["hourly"][0]["time"] == "2026-12-22T08:00"
    assert w["note"] == "Rain after 3 PM" and w["wear"][0] == "warm coat"
