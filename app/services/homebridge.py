"""Homebridge UI X REST API client.

Handles authentication (token refresh on 401), accessory listing,
single-light toggle, and batch scene actions.
"""
from __future__ import annotations

import logging
import time

import httpx

from app.cache import cache
from app.config import settings

log = logging.getLogger(__name__)

# Module-level token — safe for single-worker async
_token: str | None = None

# Light ID filter + display-name overrides (loaded once at first refresh)
_light_names: dict[str, str] | None = None

# Recent writes {id: (on, when)}, so a refresh that began earlier can't undo them
_recent: dict[str, tuple[bool, float]] = {}


def _get_light_names() -> dict[str, str]:
    """Lazy-load light name map so config file is read after startup."""
    global _light_names
    if _light_names is None:
        _light_names = settings.load_light_names()
        if _light_names:
            log.info(
                "Light filter active: %d IDs configured", len(_light_names)
            )
    return _light_names


async def _login(client: httpx.AsyncClient) -> str:
    global _token
    resp = await client.post(
        f"{settings.HOMEBRIDGE_URL}/api/auth/login",
        json={
            "username": settings.HOMEBRIDGE_USERNAME,
            "password": settings.HOMEBRIDGE_PASSWORD,
        },
    )
    resp.raise_for_status()
    _token = resp.json()["access_token"]
    log.info("Authenticated with Homebridge")
    return _token


def _headers() -> dict[str, str]:
    if _token:
        return {"Authorization": f"Bearer {_token}"}
    return {}


async def _authed_get(client: httpx.AsyncClient, path: str):
    """GET with auto-reauth on 401."""
    resp = await client.get(
        f"{settings.HOMEBRIDGE_URL}{path}", headers=_headers()
    )
    if resp.status_code == 401:
        await _login(client)
        resp = await client.get(
            f"{settings.HOMEBRIDGE_URL}{path}", headers=_headers()
        )
    resp.raise_for_status()
    return resp.json()


async def _authed_put(client: httpx.AsyncClient, path: str, body: dict):
    """PUT with auto-reauth on 401."""
    resp = await client.put(
        f"{settings.HOMEBRIDGE_URL}{path}", json=body, headers=_headers()
    )
    if resp.status_code == 401:
        await _login(client)
        resp = await client.put(
            f"{settings.HOMEBRIDGE_URL}{path}", json=body, headers=_headers()
        )
    resp.raise_for_status()
    return resp.json() if resp.content else None


# ---- Public API --------------------------------------------------------


async def fetch_accessories(client: httpx.AsyncClient) -> list[dict]:
    """Return simplified list of light-type accessories.

    When LIGHT_IDS or LIGHT_CONFIG_PATH is set, only matching accessories
    are returned and display names are overridden where configured.
    """
    started = time.monotonic()
    raw = await _authed_get(client, "/api/accessories")
    name_map = _get_light_names()
    filter_active = bool(name_map)

    lights: list[dict] = []
    for acc in raw:
        uid = acc.get("uniqueId")
        stype = acc.get("type", "")
        if stype not in ("Lightbulb", "Switch", "Outlet"):
            continue

        # If a filter is configured, skip lights not in the map
        if filter_active and uid not in name_map:
            continue

        values = acc.get("values", {})
        hb_name = acc.get(
            "serviceName",
            acc.get("accessoryInformation", {}).get("Name", "Unknown"),
        )
        # Use configured display name if non-empty, else Homebridge name
        display_name = name_map.get(uid, "") or hb_name

        lights.append(
            {
                "uniqueId": uid,
                "name": display_name,
                "type": stype,
                "on": bool(values.get("On", False)),
                "brightness": values.get("Brightness"),
                "room": acc.get("instance", {}).get("name"),
            }
        )
    for light in lights:
        written = _recent.get(light["uniqueId"])
        if written and written[1] >= started:
            light["on"] = written[0]
    return lights


def apply_state(ids: list[str], on: bool) -> None:
    """Reflect a successful write in the cache without waiting for a refresh."""
    now = time.monotonic()
    _recent.update({uid: (on, now) for uid in ids})
    for light in cache.get("lights")["data"] or []:
        if light["uniqueId"] in ids:
            light["on"] = on


def lights_to_turn_off() -> list[str]:
    """Cached lights that are on. Unlisted outlets and switches are never touched."""
    filtered = bool(_get_light_names())
    return [
        light["uniqueId"]
        for light in cache.get("lights")["data"] or []
        if light["on"] and (filtered or light["type"] == "Lightbulb")
    ]


async def toggle_light(client: httpx.AsyncClient, unique_id: str) -> dict:
    """Toggle a single light and return its new state."""
    raw = await _authed_get(client, "/api/accessories")
    target = None
    for acc in raw:
        if acc.get("uniqueId") == unique_id:
            target = acc
            break
    if not target:
        raise ValueError(f"Accessory {unique_id} not found")

    current_on = target.get("values", {}).get("On", False)
    new_val = not current_on

    await _authed_put(
        client,
        f"/api/accessories/{unique_id}",
        {"characteristicType": "On", "value": new_val},
    )

    apply_state([unique_id], new_val)

    return {
        "uniqueId": unique_id,
        "name": target.get("serviceName", "Unknown"),
        "on": new_val,
    }


async def set_lights(
    client: httpx.AsyncClient, unique_ids: list[str], *, on: bool
) -> dict:
    """Set a batch of lights on or off.

    Returns {success_ids, failed_ids, errors, timestamp}.
    """
    success_ids: list[str] = []
    failed_ids: list[str] = []
    errors: list[dict] = []
    for uid in unique_ids:
        try:
            await _authed_put(
                client,
                f"/api/accessories/{uid}",
                {"characteristicType": "On", "value": on},
            )
            success_ids.append(uid)
        except Exception as e:
            log.warning("Failed to set light %s to %s: %s", uid, on, e)
            failed_ids.append(uid)
            errors.append({"uniqueId": uid, "error": str(e)})
    apply_state(success_ids, on)
    return {
        "success_ids": success_ids,
        "failed_ids": failed_ids,
        "errors": errors,
        "timestamp": time.time(),
    }
