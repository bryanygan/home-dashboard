import pytest

from app.services.outfit import advise


def hour(t="2026-12-22T15:00", prob=0, code=0):
    return {"time": t, "precip_probability": prob, "code": code}


@pytest.mark.parametrize("temp,first", [
    (24, "heavy coat"), (25, "warm coat"), (40, "jacket"),
    (55, "light layer"), (68, "t-shirt"), (80, "shorts"),
])
def test_temperature_bands(temp, first):
    assert advise(temp, 0, [])[0][0] == first


def test_rain_adds_umbrella_and_note():
    wear, note = advise(45, 0, [hour("2026-12-22T14:00", 10), hour(prob=60, code=61)])
    assert "umbrella" in wear and "waterproof shoes" in wear
    assert note == "Rain after 3 PM"


def test_snow_uses_boots():
    wear, note = advise(30, 0, [hour(prob=80, code=73)])
    assert "waterproof boots" in wear and "umbrella" not in wear
    assert note == "Snow after 3 PM"


def test_wind_note():
    assert advise(45, 25, [hour()])[1] == "Windy, zip up"


def test_missing_temperature():
    assert advise(None, None, []) == ([], None)
