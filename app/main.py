"""SmartPanel — lightweight local hub API for Raspberry Pi."""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import Depends, FastAPI
from fastapi.staticfiles import StaticFiles

from app.auth import verify_api_key
from app.cache import cache
from app.config import Settings, settings
from app.safe import redact
from app.routes import dashboard, health, lights
from app.routes import network as network_routes
from app.routes import pihole as pihole_routes
from app.routes import day
from app.routes import afternoon
from app.routes import weather as weather_routes
from app.routes import session as session_routes
from app.routes import spotify as spotify_routes
from app.services import canvas, gcal, homebridge, network, pihole, projects, scores, todos, tracker, transit, weather

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("smartpanel")


async def _refresh_loop(
    key: str,
    fetcher,
    interval: int,
    timeout: float = 5.0,
    initial_delay: float = 0.0,
    retry: int | None = None,
):
    """Generic background refresh: call *fetcher*, store result in cache."""
    if initial_delay:
        await asyncio.sleep(initial_delay)
    while True:
        wait = interval
        try:
            data = await asyncio.wait_for(fetcher(), timeout=timeout)
            cache.set(key, data)
            log.debug("Refreshed %s", key)
        except asyncio.CancelledError:
            break
        except Exception as e:
            message = redact(str(e) or type(e).__name__)
            log.warning("Refresh %s failed: %s", key, message)
            cache.set_error(key, message)
            wait = retry or min(interval, 60)  # e.g. booted before the router
        await asyncio.sleep(wait)


@asynccontextmanager
async def lifespan(app: FastAPI):
    client = httpx.AsyncClient(timeout=httpx.Timeout(10.0))
    # Separate client so HOMEBRIDGE_VERIFY_TLS=false can't weaken other requests
    hb_client = httpx.AsyncClient(
        timeout=httpx.Timeout(5.0),
        verify=settings.HOMEBRIDGE_VERIFY_TLS,
    )
    app.state.http = client
    app.state.homebridge = hb_client

    # Stagger startup slightly so not everything hits at t=0
    tasks = [
        asyncio.create_task(
            _refresh_loop(
                "lights",
                lambda: homebridge.fetch_accessories(hb_client),
                settings.REFRESH_LIGHTS,
                initial_delay=0,
            )
        ),
        asyncio.create_task(
            _refresh_loop(
                "network",
                network.check_all,
                settings.REFRESH_NETWORK,
                timeout=8.0,
                initial_delay=2,
            )
        ),
        asyncio.create_task(
            _refresh_loop(
                "weather",
                lambda: weather.fetch_today(client),
                settings.REFRESH_WEATHER,
                timeout=10.0,
                initial_delay=3,
            )
        ),
        asyncio.create_task(
            _refresh_loop(
                "departures",
                lambda: transit.fetch_departures(client),
                30,
                timeout=300.0,  # the first run downloads the timetable
                initial_delay=2,
                retry=60,
            )
        ),
        asyncio.create_task(
            _refresh_loop(
                "scores",
                lambda: scores.fetch_scores(client),
                30,
                timeout=45.0,
                initial_delay=4,
            )
        ),
    ]

    if settings.PIHOLE_APP_PASSWORD:  # optional: blank means no Pi-hole
        tasks.append(
            asyncio.create_task(
                _refresh_loop(
                    "pihole",
                    lambda: pihole.fetch_status(client),
                    settings.REFRESH_PIHOLE,
                    initial_delay=1,
                )
            )
        )

    # Personal sources: each one only if it has a link or token
    sources = {
        "calendar": (lambda: gcal.fetch_events(client), settings.REFRESH_CALENDAR),
        "canvas": (lambda: canvas.fetch_assignments(client), settings.REFRESH_CANVAS),
        "todos": (lambda: todos.fetch_todos(client), settings.REFRESH_TODOS),
    }
    for key in day.panels():
        fetcher, interval = sources[key]
        tasks.append(asyncio.create_task(_refresh_loop(key, fetcher, interval, timeout=45.0)))

    if settings.GITHUB_USER:  # every 6 hours is plenty, and well within GitHub's limits
        tasks.append(asyncio.create_task(_refresh_loop(
            "projects", lambda: projects.fetch_projects(client), 6 * 3600, timeout=15.0, retry=900,
        )))

    if settings.EVENT_TRACKER_URL:
        tasks.append(asyncio.create_task(_refresh_loop(
            "tracker", lambda: tracker.fetch_tracker(client), 900, timeout=75.0, initial_delay=5, retry=120,
        )))

    # Placeholder for future fitness integration
    cache.set("fitness", {"placeholder": True})

    Settings.validate()

    log.info(
        "SmartPanel started — %d background jobs, port %s",
        len(tasks),
        settings.PORT,
    )
    yield

    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    await client.aclose()
    await hb_client.aclose()
    log.info("SmartPanel shutdown complete")


app = FastAPI(
    title="SmartPanel",
    version="0.1.0",
    lifespan=lifespan,
    dependencies=[Depends(verify_api_key)],
)

app.include_router(health.router)
app.include_router(lights.router)
app.include_router(pihole_routes.router)
app.include_router(network_routes.router)
app.include_router(weather_routes.router)
app.include_router(day.router)
app.include_router(afternoon.router)
app.include_router(dashboard.router)
app.include_router(session_routes.router)
app.include_router(spotify_routes.router)
# Mounted last so it never shadows /api or /healthz
app.mount("/", StaticFiles(directory=Path(__file__).parent.parent / "web", html=True), name="web")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host=settings.HOST,
        port=settings.PORT,
        log_level="info",
    )
