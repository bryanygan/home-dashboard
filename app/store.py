"""Tiny persisted sets of ids."""
from __future__ import annotations

import json
import os

from app.config import settings


def _path(name: str) -> str:
    return os.path.join(settings.DATA_DIR, f"{name}.json")


def read_ids(name: str) -> set[str]:
    try:
        with open(_path(name), encoding="utf-8") as f:
            return set(json.load(f))
    except (OSError, ValueError, TypeError):
        return set()


def set_id(name: str, item: str, present: bool) -> None:
    ids = read_ids(name)
    ids.add(item) if present else ids.discard(item)
    os.makedirs(settings.DATA_DIR, exist_ok=True)
    with open(_path(name), "w", encoding="utf-8") as f:
        json.dump(sorted(ids), f)
