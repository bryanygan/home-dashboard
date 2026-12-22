import asyncio

import httpx

from app.services import scores


def team(abbr, side, score, leaders=None):
    out = {"homeAway": side, "team": {"abbreviation": abbr, "shortDisplayName": abbr.title()}, "score": score}
    if leaders:
        out["leaders"] = leaders
    return out


def event(id_, date, state, home, away, detail="x"):
    return {"id": id_, "date": date, "competitions": [{
        "status": {"type": {"state": state, "shortDetail": detail}},
        "competitors": [home, away],
    }]}


def leader(name, who, value):
    return {"name": name, "shortDisplayName": name[:3].title(),
            "leaders": [{"displayValue": value, "athlete": {"shortName": who}}]}


LIVE = event("1", "2026-12-23T00:30Z", "in",
             team("PHI", "home", "55", [leader("points", "T. Maxey", "21"), leader("rating", "X", "9")]),
             team("HOU", "away", "50"), "Q2 4:12")
SCHEDULE = [
    event("0", "2026-12-21T00:00Z", "post",
          team("CHA", "home", {"value": 107.0, "displayValue": "107"}),
          team("PHI", "away", {"value": 96.0, "displayValue": "96"}), "Final"),
    event("2", "2026-12-26T00:00Z", "pre", team("PHI", "home", None), team("BOS", "away", None)),
    event("3", "2026-12-28T00:00Z", "pre", team("LAL", "home", None), team("PHI", "away", None)),
]


def run(nba=(), schedule=(), nfl=()):
    scores._schedule = (0.0, None)

    def handler(request):
        path = request.url.path
        if path.endswith("/teams/phi/schedule"):
            return httpx.Response(200, json={"events": list(schedule)})
        return httpx.Response(200, json={"events": list(nfl if "/nfl/" in path else nba)})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await scores.fetch_scores(c)

    return asyncio.run(go())


def test_parses_scoreboard_game_and_leaders():
    g = run(nba=[LIVE])["sixers"]
    assert g["state"] == "in" and g["detail"] == "Q2 4:12"
    assert g["home"] == {"abbr": "PHI", "name": "Phi", "score": "55"}
    assert g["leaders"] == [{"name": "T. Maxey", "text": "21 Poi"}]


def test_falls_back_to_schedule():
    g = run(schedule=SCHEDULE)["sixers"]
    assert g["id"] == "0" and g["away"]["score"] == "96" and g["leaders"] == []


def test_next_home_excludes_away_and_finished():
    assert run(schedule=SCHEDULE)["next_home"] == [
        {"id": "2", "start": 1798243200.0, "opponent": "Bos"}
    ]


def test_eagles_bye_is_null():
    other = event("5", "2026-12-21T18:00Z", "post", team("NYG", "home", "3"), team("DAL", "away", "7"))
    assert run(nfl=[other])["eagles"] is None


def test_empty_offseason():
    assert run() == {"sixers": None, "eagles": None, "next_home": []}
